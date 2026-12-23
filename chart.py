"""One bounded local run. No scheduler, AI client or automatic restart."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import gamectl as ctl
from pilot import needs_care, signature

AI_CALL_LIMIT = 0
MAX_INPUTS = 128
MODES = {"walk", "travel", "talk", "fight", "train", "heal", "save"}


def position(state):
    f = state.get("field")
    return [f["map"], f["x"], f["y"]] if f else None


def validate(plan):
    if not isinstance(plan, list) or not 1 <= len(plan) <= 32:
        raise ValueError("チャートは1〜32区間")
    for step in plan:
        mode = step["mode"]
        if mode not in MODES or type(step.get("slot", 1)) is not int or step.get("slot", 1) not in range(1,5):
            raise ValueError("未対応の操作または技")
        if mode in ("walk", "travel", "train"):
            if not isinstance(step.get("map"), str) or len(step["to"]) != 2 or not all(type(n) is int for n in step["to"]):
                raise ValueError("地図と目的地が必要です")
        if mode == "train" and not 1 <= step["level"] <= 100:
            raise ValueError("目標レベルを確認してください")


def field_ready(state, examples):
    return (position(state) and not state["locked"] and not state["battle"]
            and not state["screen"]["arrow"] and
            signature(state, "field") in examples.get("field", []))


def perform(step, mode, limit):
    if mode == "travel":
        return ctl.travel((step["map"], *step["to"]), limit)
    args = SimpleNamespace(action="auto", mode=mode, to=step.get("to"),
                           slot=step.get("slot",1), level=step.get("level"),
                           step_frames=12, limit=limit)
    result = ctl.automate(args)
    return result["reason"], result["inputs"]


def run(plan, examples):
    validate(plan)
    count = done = 0
    reason = "予定区間を完了"
    for index, step in enumerate(plan):
        if (ctl.DATA / "stop").exists():
            return "停止指示", count, done
        state, _ = ctl.read_state()
        mode = step["mode"]
        if "start" in step and position(state) != step["start"]:
            return "出発位置が異なります", count, done
        if mode in ("walk","train","travel","save"):
            if not field_ready(state, examples):
                return "歩行画面を確認できません", count, done
            if mode in ("walk","train") and position(state)[0] != step["map"]:
                return "地図が異なります", count, done
            if mode != "save" and (not state["party"] or needs_care(state["party"])):
                return "回復が必要です", count, done
        if mode == "save" and not all(examples.get(k) for k in ("save_select","save_yes")):
            return "レポート画面の登録が必要です", count, done
        if count >= MAX_INPUTS or (mode == "save" and MAX_INPUTS-count < 6):
            return "入力上限", count, done
        quota = ctl.quota.status()["state"]
        if quota != "ok" and not (quota == "save" and mode == "save"):
            if quota == "save" and mode in ("walk","train","travel") and MAX_INPUTS-count >= 6 and all(
                    examples.get(k) for k in ("save_select","save_yes")):
                why, used = perform({}, "save", MAX_INPUTS-count)
                return "利用枠の停止準備・" + why, count+used, done
            return "利用枠の確認が必要です", count, done
        why, used = perform(step, mode, MAX_INPUTS-count)
        count += used
        if (ctl.DATA / "stop").exists():
            return "停止指示", count, done
        after, _ = ctl.read_state()
        ready = field_ready(after, examples)
        following = plan[index+1]["mode"] if index+1 < len(plan) else None
        if mode == "walk" and why not in ("入力結果を確認できないため停止", "画面が変化しないため停止"):
            # Only continue a planned interruption when its next control is known.
            if following == "talk" and after["locked"] and not after["battle"] and after["screen"]["arrow"]:
                done += 1
                continue
            if (following == "fight" and after["battle"] and after["flags"] in (0,4)
                    and signature(after,"fight") in examples.get("fight", [])):
                done += 1
                continue
        if mode in ("walk","travel"):
            ok = ready and position(after) == [step["map"], *step["to"]]
        elif mode == "train":
            ok = ready and after["party"] and after["party"][0]["level"] >= step["level"]
        elif mode == "save":
            ok = why == "セーブファイルの更新を確認"
        elif mode == "heal":
            ok = why == "回復完了" and ready
        else:
            ok = used > 0 and ready
        if not ok:
            return why, count, done
        done += 1
    return reason, count, done


def main(path):
    plan = json.loads(Path(path).read_text())
    validate(plan)
    with ctl.controller():
        if (ctl.DATA / "stop").exists():
            raise SystemExit("停止中です")
        try:
            ctl.quota.guard(ctl.DATA)
            if ctl.verify() != "BPEJ":
                raise RuntimeError("日本語版専用です")
            info = ctl.summary()
            with ctl.database() as db:
                active = ctl.race.current(db)
            if not (info.get("trial") or info.get("fresh")) or not active or active[1] != info["boot"]:
                raise RuntimeError("計測中の試走を確認してください")
            ctl.chart_boot = info["boot"]
            ctl.record("plan", [s.get("label", s["mode"]) for s in plan])
            examples = json.loads(ctl.examples_path().read_text())
            reason, count, done = run(plan, examples)
        finally:
            stop = ctl.DATA / "stop"
            if not stop.exists():
                stop.touch()
            ctl.chart_boot = None
        result = dict(reason=reason, inputs=count, completed=done, ai_calls=0, ai_limit=AI_CALL_LIMIT)
        ctl.record("chart", result)
        ctl.record("decision", f"停止・{reason}（{done}/{len(plan)}区間、{count}入力）")
        print(json.dumps(result, ensure_ascii=False))
        ctl.capture(with_state=True)


if __name__ == "__main__":
    main(sys.argv[1])
