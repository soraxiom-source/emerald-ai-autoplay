"""Timing for AI attempts. All durations in the journal are seconds."""
import time

GYMS = ["カナズミ", "ムロ", "キンセツ", "フエン", "トウカ", "ヒワマキ", "トクサネ", "ルネ", "殿堂入り"]
GOALS = [7200, 3600, 1800, 900]


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY, category TEXT NOT NULL, boot TEXT UNIQUE NOT NULL,
        started REAL NOT NULL, initial_igt REAL NOT NULL, initial_badges INTEGER NOT NULL,
        ended REAL, result TEXT, final_igt REAL, direct INTEGER DEFAULT 0, local INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS splits(
        attempt INTEGER, stage INTEGER, elapsed REAL, igt REAL, PRIMARY KEY(attempt, stage))""")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS single_run ON attempts((1)) WHERE ended IS NULL")


def current(db):
    return db.execute("SELECT id,boot,started,initial_igt,initial_badges FROM attempts WHERE ended IS NULL").fetchone()


def start(db, game, now):
    if current(db):
        raise ValueError("計測中です")
    if game["fresh"]:
        if game["inputs"] or game.get("badges"):
            raise ValueError("通し計測は新規起動後の最初の入力前に開始してください")
        category, initial, badges = "full", 0, 0
    else:
        if not game.get("field") or game.get("igt") is None or game.get("badges") is None:
            raise ValueError("途中試走はセーブを読み込み、マップ上で開始してください")
        category, initial, badges = "trial", game["igt"], game["badges"]
    if db.execute("SELECT 1 FROM attempts WHERE boot=?", (game["boot"],)).fetchone():
        raise ValueError("この起動分は計測済みです")
    db.execute("""INSERT INTO attempts(category,boot,started,initial_igt,initial_badges)
                  VALUES (?,?,?,?,?)""", (category, game["boot"], now, initial, badges))


def sample(db, game, now, finish=False):
    run = current(db)
    if not run:
        if finish:
            raise ValueError("計測が開始されていません")
        return
    key, boot, started, initial, badges = run
    if game["boot"] != boot:
        if finish:
            raise ValueError("別の起動分です")
        return
    clock, mask = game.get("igt"), game.get("badges")
    if clock is None or clock < initial or mask is None or mask & badges != badges or now < started:
        if finish:
            raise ValueError("時計またはバッジを確認してください")
        return
    if finish and mask != 255:
        raise ValueError("バッジ8個を確認できません")
    elapsed, igt = now - started, clock - initial
    for i in range(8):
        if (mask & ~badges) & (1 << i):
            db.execute("INSERT OR IGNORE INTO splits VALUES (?,?,?,?)", (key, i, elapsed, igt))
    if finish:
        db.execute("INSERT INTO splits VALUES (?,?,?,?)", (key, 8, elapsed, igt))
        db.execute("UPDATE attempts SET ended=?,result='clear',final_igt=? WHERE id=?", (now, igt, key))


def abandon(db, now):
    db.execute("UPDATE attempts SET ended=?,result='stopped' WHERE ended IS NULL", (now,))


def report(db, game=None, now=None):
    now = time.time() if now is None else now
    row = db.execute("""SELECT id,category,boot,started,initial_igt,initial_badges,
                        ended,result,final_igt,direct,local FROM attempts ORDER BY id DESC LIMIT 1""").fetchone()
    result = dict(stages=GYMS, goals=GOALS)
    if not row:
        return result
    key, category, boot, started, initial, badges, end, status, igt, direct, local = row
    elapsed = (now if end is None else end) - started
    if end is None and game and game["boot"] == boot and game.get("igt") is not None:
        if game["igt"] >= initial:
            igt = game["igt"] - initial
    # Compare only against an earlier completed full run, never a trial.
    best = db.execute("""SELECT id,ended-started FROM attempts
                         WHERE category='full' AND result='clear' AND id<?
                         ORDER BY ended-started LIMIT 1""", (key,)).fetchone() if category == "full" else None
    baseline = dict(db.execute("SELECT stage,elapsed FROM splits WHERE attempt=?", (best[0],))) if best else {}
    times = []
    estimate = None
    for stage, real, game_time in db.execute("SELECT stage,elapsed,igt FROM splits WHERE attempt=? ORDER BY elapsed", (key,)):
        delta = real - baseline[stage] if stage in baseline else None
        times.append(dict(stage=stage, real=real, igt=game_time, delta=delta))
        if best and delta is not None and stage < 8:
            estimate = best[1] + delta
    if end is not None or (estimate is not None and estimate < elapsed):
        estimate = None
    result.update(id=key, category=category, status=status or "running", seconds=elapsed,
                  igt=igt, skipped=badges, splits=times, estimate=estimate, local=local,
                  total=local+direct, pb=best[1] if best else None)
    return result
