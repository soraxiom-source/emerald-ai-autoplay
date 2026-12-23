"""Chat-operated Emerald controller and read-only spectator dashboard."""
import argparse
import base64
import fcntl
import ipaddress
import json
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
import zlib
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import race
import quota
import routes
from uuid import UUID
from pilot import DIRECTIONS, REGIONS, Routine, signature, teach

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "session"
DATA.mkdir(exist_ok=True)
BUTTONS = "A B Start Select Up Down Left Right L R".split()
END = b"<|END|>"
chart_boot = None


def command(name, *args):
    if name == "mgba-http.button.hold":
        if chart_boot is not None:
            info = summary()
            if info.get("boot") != chart_boot or not (info.get("trial") or info.get("fresh")):
                raise RuntimeError("試走が変わりました")
        quota.guard(DATA)
    wire = ",".join([name, *map(str, args)]).encode() + END
    with socket.create_connection(("127.0.0.1", 8888), timeout=2) as sock:
        sock.sendall(wire)
        reply = bytearray()
        while END not in reply:
            chunk = sock.recv(4096)
            if not chunk or len(reply) > 262144:
                raise RuntimeError("mGBA 応答エラー")
            reply.extend(chunk)
    value = reply.partition(END)[0].decode().strip()
    if "<|ERROR|>" in value:
        raise RuntimeError(value)
    return value


def verify():
    code = command("core.getGameCode")
    if code.split("-")[-1] not in {"BPE" + c for c in "EJDFIS"}:
        raise RuntimeError("エメラルドのROMを選択してください: " + code)
    return code


def capture(with_state=False):
    code = verify()
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        shot = Path(tmp) / "frame.png"
        if with_state:
            raw = command("emerald.state", "snapshot", shot)
        else:
            command("core.screenshot", shot)
        if not shot.is_file() or not shot.read_bytes().startswith(b"\x89PNG"):
            raise RuntimeError("画像を取得できません")
        shot.replace(DATA / "frame.png")
    if with_state:
        (DATA / "observed.json").write_text(raw)
        return json.loads(raw), zlib.crc32(raw.encode())
    return code


def database():
    db = sqlite3.connect(DATA / "journal.sqlite")
    db.execute("CREATE TABLE IF NOT EXISTS events(kind TEXT, value TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)")
    race.setup(db)
    return db


def record(kind, value, local=False, trace=None):
    with database() as db:
        db.execute("INSERT INTO events(kind,value) VALUES (?,?)", (kind,json.dumps(value,ensure_ascii=False)))


        if kind == "input":
            if trace:
                db.execute("INSERT INTO events(kind,value) VALUES ('step',?)", (json.dumps(trace),))
            if local:
                db.execute("UPDATE attempts SET local=local+1 WHERE ended IS NULL")
            else:
                db.execute("UPDATE attempts SET direct=direct+1 WHERE ended IS NULL")


def journal(game=None):
    with database() as db:
        timing = race.report(db, game)
        note = db.execute("SELECT value FROM events WHERE kind='decision' ORDER BY rowid DESC LIMIT 1").fetchone()
        plan = db.execute("SELECT value FROM events WHERE kind='plan' ORDER BY rowid DESC LIMIT 1").fetchone()
        events = db.execute("SELECT at,value FROM events WHERE kind='input' ORDER BY rowid DESC LIMIT 12").fetchall()
        last = db.execute("SELECT value FROM events WHERE kind='routine' ORDER BY rowid DESC LIMIT 1").fetchone()
    return dict(
        race=timing,
        decision=json.loads(note[0]) if note else None,
        routine=json.loads(last[0]) if last else None,
        plan=json.loads(plan[0]) if plan else ["ROMを接続", "ミシロタウンで冒険開始", "最初の相棒を選ぶ", "カナズミジムに挑戦"],
        history=[[t, json.loads(v)] for t, v in events],
    )


@contextmanager
def controller():
    with (DATA / "controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("操作中です。完了を待ってください")
        yield


def read_state():
    raw = command("emerald.state", "grid")
    return json.loads(raw), zlib.crc32(raw.encode())


def examples_path():
    return DATA / "bpej-screens.json"


def summary():
    return json.loads(command("emerald.state", "summary"))


def active_save():
    info = summary()
    if info["fresh"] or info.get("trial"):
        return DATA / f"BPEJ-{UUID(info['boot'])}.sav"
    return DATA / "BPEJ.sav"


def checkpoint(state):
    field = state.get("field")
    pos = [field[k] for k in ("map", "x", "y")] if field else None
    return [pos, state["locked"], state["battle"], state["callback"]]


def log_step(label, key, frames, delay, state, local=False):
    trace = None
    if state is not None:
        try:
            after = summary()
            trace = dict(boot=after["boot"], key=key, frames=frames, delay=delay,
                         start=checkpoint(state), end=checkpoint(after))
        except (OSError, RuntimeError, KeyError):
            pass
    record("input", f"{label} · {key} × {frames}f", local, trace)


def replay(start, end):
    with database() as db:
        rows = db.execute("SELECT value FROM events WHERE kind='step' AND rowid BETWEEN ? AND ? ORDER BY rowid",
                          (start, end)).fetchall()
    if not 1 <= len(rows) <= 128:
        raise ValueError("再生は1〜128操作です")
    steps = [json.loads(row[0]) for row in rows]
    if any(s["boot"] != steps[0]["boot"] or s["key"] not in DIRECTIONS or
           s["start"][0] is None or any(s["start"][1:3]) for s in steps):
        raise ValueError("同じ試走の歩行区間を指定してください")
    for step in steps:
        state = summary()
        if (DATA / "stop").exists() or checkpoint(state) != step["start"]:
            print("開始位置または画面が変わったため中断")
            break
        command("mgba-http.button.hold", step["key"], step["frames"], step["delay"])
        log_step("歩行区間の再生", step["key"], step["frames"], step["delay"], state, True)
        if checkpoint(summary()) != step["end"]:
            print("想定外の移動または遭遇で中断")
            break


def travel(goal, limit):
    if (DATA / "stop").exists():
        raise RuntimeError("停止中です")
    info = summary()
    if not (info.get("trial") or info.get("fresh")) or verify() != "BPEJ":
        raise RuntimeError("日本語版の研究用セッションが必要です")
    start = checkpoint(info)[0]
    if not start or info["locked"] or info["battle"]:
        raise RuntimeError("歩行可能な場所から開始してください")
    path = routes.plan(routes.history(DATA), tuple(start), goal)
    if path is None:
        return "記録に経路なし", 0
    count = 0
    for step in path[:limit]:
        state = summary()
        if state["boot"] != info["boot"] or checkpoint(state) != step["start"]:
            return "位置または画面の変化", count
        if (DATA / "stop").exists():
            return "停止指示", count
        command("mgba-http.button.hold", step["key"], step["frames"], step["delay"])
        count += 1
        log_step("過去の経路を利用", step["key"], step["frames"], step["delay"], state, True)
        after = summary()
        if after["boot"] != info["boot"] or checkpoint(after) != step["end"]:
            return "遭遇または経路のずれ", count
    return ("目的地に到着" if count == len(path) else "操作上限"), count


def send_checked(action, token, routine, observed):
    if routine.mode in ("walk", "train") and not observed["battle"]:
        state, _ = read_state()
        field = state["field"]
        if not field or state["locked"] or state["battle"] or state["screen"]["arrow"]:
            raise RuntimeError("移動が中断されました")
        for key in ("map", "x", "y", "facing"):
            if field[key] != observed["field"][key]:
                raise RuntimeError("位置が変わりました")
        dx, dy = DIRECTIONS[action.key]
        if (field["grid"][field["y"]+dy][field["x"]+dx] != "."
                or state["callback"] != observed["callback"] or state["party"] != observed["party"]
                or (DATA / "stop").exists()):
            raise RuntimeError("移動先を再確認します")
        command("mgba-http.button.hold", action.key, action.frames, action.delay)
        return
    if routine.mode == "talk" and action.key == "B":
        # The arrow bobs every few frames. Match the dialog and controls twice.
        state, _ = read_state()
        if routine.decide(state) != action or (DATA / "stop").exists():
            raise RuntimeError("会話が切り替わりました")
        command("mgba-http.button.hold", "B", action.frames, action.delay)
    else:
        command("mgba-http.button.hold", action.key, action.frames, action.delay, token)


def automate(args):
    path = examples_path()
    examples = json.loads(path.read_text()) if path.exists() else {}
    if args.action == "learn":
        raw = (DATA / "observed.json").read_text()
        if zlib.crc32(raw.encode()) != args.token:
            raise RuntimeError("最新の観察結果を確認してください")
        observed = json.loads(raw)
        state, _ = read_state()
        if signature(observed, args.name) != signature(state, args.name):
            raise RuntimeError("観察後に対象の画面が変化しました")
        teach(observed, args.name, examples)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(examples))
        tmp.replace(path)
        return
    if args.action == "inspect":
        return
    target = tuple(args.to) if args.to else None
    routine = Routine(args.mode, examples, target, args.level, args.slot, args.step_frames,
                      [tuple(point) for point in getattr(args, "via", [])])
    stop = DATA / "stop"
    if stop.exists():
        raise RuntimeError("ローカル操作を停止中です。再開時に resume を実行してください")
    reason = "操作上限に到達"
    previous = None
    save = active_save() if args.mode == "save" else None
    before = None
    started = time.monotonic()
    count = 0
    for _ in range(args.limit):
        state, token = read_state()
        if stop.exists():
            reason = "停止指示"
            break
        action = routine.decide(state)
        if isinstance(action, str):
            reason = action
            break
        if previous == (token, action.key):
            reason = "画面が変化しないため停止"
            break
        if args.mode == "save" and before is None and save.exists():
            if save.stat().st_size != 131072:
                raise RuntimeError("セーブサイズの確認が必要です")
            before = save.read_bytes()
            backup = DATA / "backups"
            backup.mkdir(exist_ok=True)
            shutil.copyfile(save, backup / f"BPEJ-{time.time_ns()}.sav")
        if stop.exists():
            reason = "停止指示"
            break
        try:
            send_checked(action, token, routine, state)
        except (RuntimeError, OSError):
            reason = "入力結果を確認できないため停止"
            break
        log_step(action.label, action.key, action.frames, action.delay, state, local=True)
        previous = token, action.key
        count += 1
    if args.mode == "save" and routine.confirmed and reason not in ("停止指示", "入力結果を確認できないため停止"):
        if save.exists() and save.stat().st_size == 131072 and save.read_bytes() != before:
            reason = "セーブファイルの更新を確認"
        else:
            reason = "保存未確認。再入力前に画面を確認"
    result = dict(mode=args.mode, reason=reason, inputs=count, slot=args.slot, step_frames=args.step_frames, seconds=round(time.monotonic()-started, 2))
    record("routine", result)
    print(json.dumps(result, ensure_ascii=False))
    return result


def serve(port, vpn, clear=False):
    folder = ROOT / "clear"
    live = ("接続待ち", None, None, None)

    watching = 0
    telemetry = None

    def refresh():
        nonlocal live, telemetry
        next_sample = 0
        last_badges = None
        while True:
            try:
                code, speed, measured, data = command("emerald.frame").split(":", 3)
                live = (code, base64.b64decode(data), int(speed), float(measured))
                if code == "BPEJ" and time.monotonic() >= next_sample:
                    next_sample = time.monotonic() + 0.4
                    try:
                        telemetry = summary()
                        signature = telemetry["boot"], telemetry.get("badges")
                        if signature != last_badges:
                            with database() as db:
                                race.sample(db, telemetry, time.time())
                            last_badges = signature
                    except (OSError, RuntimeError, ValueError, KeyError, sqlite3.Error):
                        telemetry = None
            except (OSError, RuntimeError, ValueError) as exc:
                telemetry = None
                live = ("接続待ち" if isinstance(exc,OSError) else str(exc), None, None, None)
            time.sleep(0.06 if live[1] and time.monotonic() < watching else 1)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/pause":
                return self.send_error(404)
            address, port = self.server.server_address
            hosts = {f"{address}:{port}"}
            if address == "127.0.0.1":
                hosts.add(f"localhost:{port}")
            host = self.headers.get("Host")
            if (host not in hosts or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get("X-Emerald-Control") != "pause"):
                return self.send_error(403)
            (folder / "pause" if clear else DATA / "stop").touch()
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            nonlocal watching
            watching = time.monotonic() + 3
            status, image, speed, measured = live
            route = self.path.partition("?")[0]
            if route == "/":
                mime, body = "text/html; charset=utf-8", (ROOT/"index.html").read_bytes()
            elif clear and route == "/status":
                data = json.loads((folder / "live.json").read_text())
                game = data["game"]
                game["paused"] = (folder / "pause").exists()
                data.update(json.loads((folder / "plan.json").read_text()))
                data.update(status="レベル上げ短縮", connected=True, speed=0, measured=0,
                    race=dict(category="trial",id=1,status="stopped" if game["paused"] else "running",
                              stages=race.GYMS,goals=[],skipped=game.get("badges",0),igt=game["frame"]/59.7275))
                mime, body = "application/json", json.dumps(data).encode()
            elif clear and route in ("/frame","/audio"):
                mime, body = ("image/png",(folder/"live.png").read_bytes()) if route == "/frame" else ("application/octet-stream",(folder/"live.pcm").read_bytes())
            elif route == "/status":
                mime, body = "application/json", json.dumps(dict(status=status, connected=bool(image), speed=speed, measured=measured, game=telemetry, **journal(telemetry))).encode()
            elif route == "/audio" and image:
                try:
                    mime, body = "application/octet-stream", base64.b64decode(command("emerald.audio"))
                except (OSError, RuntimeError, ValueError):
                    self.send_error(503)
                    return
            elif route == "/frame" and image:
                mime, body = "image/png", image
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        if vpn:
            if ipaddress.ip_address(vpn) not in ipaddress.ip_network("100.64.0.0/10"):
                raise ValueError("Tailscale IPv4を指定してください")
            remote = ThreadingHTTPServer((vpn, port), Handler)
            threading.Thread(target=remote.serve_forever, daemon=True).start()
        if not clear:
            threading.Thread(target=refresh,daemon=True).start()
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action",required=True)
    server = sub.add_parser("serve")
    server.add_argument("--clear",action="store_true")
    server.add_argument("--port",type=int,default=18779)
    server.add_argument("--vpn")
    sub.add_parser("observe")
    playback = sub.add_parser("replay")
    playback.add_argument("start", type=int)
    playback.add_argument("end", type=int)
    sub.add_parser("decision").add_argument("text")
    sub.add_parser("run").add_argument("event", choices=["start", "finish", "abandon", "status"])
    sub.add_parser("plan").add_argument("steps",nargs="+")
    press = sub.add_parser("press")
    press.add_argument("button", choices=BUTTONS, nargs="+")
    press.add_argument("--delay", type=float, default=0.65)
    press.add_argument("--frames",type=int,choices=range(1,121),default=6,metavar="1..120")
    press.add_argument("--label",required=True)
    for name in ("inspect", "stop", "resume", "quota", "quota-check"):
        sub.add_parser(name)
    learn = sub.add_parser("learn")
    learn.add_argument("name", choices=REGIONS)
    learn.add_argument("token", type=int)
    auto = sub.add_parser("auto")
    auto.add_argument("mode", choices=["walk", "talk", "fight", "train", "heal", "save", "travel"])
    auto.add_argument("--map")
    auto.add_argument("--via", nargs=2, type=int, action="append", default=[])
    auto.add_argument("--grid", action="store_true")
    auto.add_argument("--to", nargs=2, type=int, metavar=("X", "Y"))
    auto.add_argument("--level", type=int)
    auto.add_argument("--slot", type=int, choices=range(1,5), default=1)
    auto.add_argument("--step-frames", type=int, choices=range(1,17), default=12, metavar="1..16")
    auto.add_argument("--limit", type=int, default=32)
    args = parser.parse_args()
    if args.action == "auto":
        if args.via and args.mode != "walk":
            parser.error("--via は walk 専用です")
        if args.mode == "travel" and not args.map:
            parser.error("移動先の --map が必要です")
        if args.mode in ("walk", "train", "travel") and not args.to:
            parser.error("移動先 --to X Y が必要です")
        if args.mode == "train" and (not args.level or not 1 <= args.level <= 100):
            parser.error("目標 --level 1〜100 が必要です")
        if not 1 <= args.limit <= 128:
            parser.error("--limit は1〜128です")
    if args.action == "quota":
        print(json.dumps(quota.status()))
        return
    if args.action == "quota-check":
        with controller():
            print(json.dumps(quota.check(DATA)))
        return
    if args.action == "stop":
        (DATA / "stop").touch()
        return
    if args.action == "resume":
        with controller():
            if quota.status()["state"] not in ("ok", "save"):
                raise RuntimeError("利用率が停止基準以上、または未確認です")
            (DATA / "quota-pause.json").unlink(missing_ok=True)
            (DATA / "stop").unlink(missing_ok=True)
        return
    if args.action == "serve":
        return serve(args.port, args.vpn, args.clear)
    if args.action == "decision":
        record("decision", args.text)
        return
    if args.action == "run":
        with controller(), database() as db:
            db.execute("BEGIN IMMEDIATE")
            game = summary() if args.event in ("start", "finish") else None
            if args.event == "start":
                race.start(db, game, time.time())
            elif args.event == "finish":
                race.sample(db, game, time.time(), finish=True)
            elif args.event == "abandon":
                race.abandon(db, time.time())
            print(json.dumps(race.report(db, game), ensure_ascii=False))
        return
    if args.action == "plan":
        record("plan",args.steps)
        return
    with controller():
        verify()
        if args.action in ("press", "auto", "replay"):
            with database() as db:
                active = race.current(db)
            if active and active[1] != summary()["boot"]:
                raise RuntimeError("前の計測が残っています。run abandon で中断を記録してください")
        if args.action == "replay":
            replay(args.start, args.end)
        if args.action in ("inspect", "learn", "auto"):
            if args.action == "auto" and args.mode == "travel":
                started = time.monotonic()
                reason, inputs = travel((args.map, *args.to), args.limit)
                result = dict(mode="travel", reason=reason, inputs=inputs,
                              seconds=round(time.monotonic()-started, 2))
                record("routine", result)
                print(json.dumps(result, ensure_ascii=False))
            else:
                automate(args)
            state, token = capture(with_state=True)
            if args.action == "auto" and not args.grid and state.get("field"):
                state["field"].pop("grid", None)
            print(json.dumps(dict(token=token, **state)))
            print(DATA / "frame.png")
            return
        if args.action == "press":
            if not 0.1 <= args.delay <= 10 or len(args.button) > 24:
                parser.error("入力は24個まで、待ち時間は0.1〜10秒です")
            for button in args.button:
                if (DATA / "stop").exists():
                    raise RuntimeError("停止中です")
                code = verify()
                state = summary() if code == "BPEJ" else None
                command("mgba-http.button.hold", button, args.frames, args.delay)
                log_step(args.label, button, args.frames, args.delay, state)
        capture()
        print(DATA / "frame.png")
    print(json.dumps(journal(),ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as exc:
        raise SystemExit(str(exc))
