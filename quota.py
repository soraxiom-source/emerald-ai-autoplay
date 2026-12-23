"""Read only the current thread's Codex usage events. No network or API key."""
import json
import math
import time
from datetime import datetime
from pathlib import Path

import os

# EMERALD_AGENT=codex|claude. Claude has no local rate-limit log, so its budget is enforced
# by the input caps of run.mjs / chart.py instead of this file.
AGENT = os.environ.get("EMERALD_AGENT", "codex").lower()
LOG = None  # set CODEX_ROLLOUT to pin a specific Codex rollout log


def log_path():
    pinned = os.environ.get("CODEX_ROLLOUT") or LOG
    if pinned:
        return Path(pinned)
    logs = sorted((Path.home() / ".codex/sessions").glob("*/*/*/rollout-*.jsonl"),
                  key=lambda p: p.stat().st_mtime)
    if not logs:
        raise FileNotFoundError("no codex rollout log")
    return logs[-1]
LIMITS = {"primary": (300, 60), "secondary": (10080, 80)}
_cached = None


def latest(path):
    global _cached
    stat = path.stat()
    key = (path, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    if _cached and _cached[0] == key:
        return _cached[1]
    with path.open("rb") as stream:
        offset = stat.st_size
        tail = b""
        while offset > 0:
            size = min(offset, 65536)
            offset -= size
            stream.seek(offset)
            lines = (stream.read(size) + tail).split(b"\n")
            tail = lines.pop(0) if offset else b""
            for line in reversed(lines):
                if b'"rate_limits"' not in line or b'"token_count"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                payload = entry.get("payload") or {}
                rates = payload.get("rate_limits")
                if (entry.get("type") == "event_msg" and payload.get("type") == "token_count"
                        and rates and rates.get("limit_id") == "codex"):
                    stamp = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
                    _cached = key, (stamp.timestamp(), rates)
                    return _cached[1]
    raise ValueError("no rate data")


def status(path=None, now=None):
    now = time.time() if now is None else now
    if path is None and AGENT == "claude":
        return dict(state="ok", agent="claude", used={}, reset=0, sampled=now)
    try:
        stamp, rates = latest(path or log_path())
        if not -30 <= now - stamp <= 300:
            raise ValueError("stale")
        used, wait = {}, []
        for name, (minutes, limit) in LIMITS.items():
            data = rates[name]
            pct, reset = data["used_percent"], data["resets_at"]
            if (data["window_minutes"] != minutes or type(pct) not in (float, int)
                    or not 0 <= pct <= 100 or type(reset) is not int or reset <= now):
                raise ValueError("invalid window")
            used[name] = pct
            if pct >= limit:
                wait.append(reset)
        return dict(state="limit" if wait else "save" if any(
            used[k] >= cap-2 for k, (_, cap) in LIMITS.items()) else "ok",
            used=used, reset=max(wait, default=0), sampled=stamp)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return dict(state="unknown")


def guard(folder, report=None):
    report = status() if report is None else report
    stop = folder / "stop"
    if stop.exists():
        raise RuntimeError("停止中です")
    if report["state"] in ("limit", "unknown"):
        try:
            with stop.open("x") as f:
                f.write("quota")
            if report["state"] == "limit":
                (folder / "quota-pause.json").write_text(json.dumps(dict(
                    reset=report["reset"], stamp=stop.stat().st_mtime_ns, inode=stop.stat().st_ino)))
        except FileExistsError:
            pass
        raise RuntimeError("利用枠の停止基準に到達" if report["state"] == "limit" else "利用率を確認できず停止")


def check(folder, report=None, now=None):
    """Called only by the scheduled preflight. Never clear a manual stop."""
    now = time.time() if now is None else now
    report = status(now=now) if report is None else report
    stop, marker = folder / "stop", folder / "quota-pause.json"
    if not stop.exists():
        try:
            guard(folder, report)
        except RuntimeError:
            pass
    if not stop.exists():
        return report
    try:
        saved = json.loads(marker.read_text())
        st = stop.stat()
        if (stop.read_text() != "quota" or st.st_ino != saved["inode"]
                or st.st_mtime_ns != saved["stamp"]):
            raise ValueError("manual")
        reset = max(saved["reset"], report.get("reset", 0))
        if (now >= reset and report["state"] in ("ok", "save")
                and report["sampled"] >= reset):
            marker.unlink()
            stop.unlink()
            return dict(report, recovered=True)
        return dict(report, state="wait", minutes=max(2, math.ceil((reset-now)/60)+1))
    except (OSError, ValueError, TypeError, KeyError):
        return dict(report, state="stopped", reason=report["state"])
