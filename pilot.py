"""Bounded, screen-checked routines. Only the caller sends controller inputs."""
from collections import deque
from typing import NamedTuple


class Input(NamedTuple):
    key: str
    label: str
    frames: int = 6
    delay: float = 0.7


# These examples are registered by the chat after looking at the corresponding screen.
REGIONS = {
    "field": (),
    "fight": ("command",),
    **{f"move{i}": ("move",) for i in range(1, 5)},
    "heal_yes": ("prompt", "choices"),
    "save_down": ("menu",),
    "save_select": ("menu",),
    "save_yes": ("prompt", "choices"),
}
DIRECTIONS = {"Up": (0, -1), "Down": (0, 1), "Left": (-1, 0), "Right": (1, 0)}


def signature(state, name):
    fields = [state["callback"], state["battle"], state["locked"]]
    if name.startswith("move"):
        fields.append(state.get("moves"))
    return fields + [state["screen"][region] for region in REGIONS[name]]


def teach(state, name, examples):
    if name == "fight" or name.startswith("move"):
        if not state["battle"] or state["flags"] not in (0, 4):
            raise ValueError("通常の野生戦でのみ登録できます")
    elif state["battle"]:
        raise ValueError("戦闘中です")
    if name == "field" and (not state["field"] or state["locked"] or state["screen"]["arrow"]):
        raise ValueError("歩行可能な場所で登録してください")
    sample = signature(state, name)
    for other in REGIONS:
        if other != name and REGIONS[other] == REGIONS[name] and sample in examples.get(other, []):
            raise ValueError("同じ画面に別の操作が登録済みです")
    entries = examples.setdefault(name, [])
    if sample not in entries:
        entries.append(sample)


def route(field, target, blocked):
    """Shortest current-map walking route. Recompute after each verified step."""
    grid = field["grid"]
    start = field["x"], field["y"]
    queue = deque([(start, [])])
    seen = {start}
    while queue:
        pos, steps = queue.popleft()
        if pos == target:
            return steps
        for direction, (dx, dy) in DIRECTIONS.items():
            x, y = pos[0] + dx, pos[1] + dy
            if (x, y) in seen or (pos, direction) in blocked:
                continue
            if 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] == ".":
                seen.add((x, y))
                queue.append(((x, y), steps + [direction]))
    return None


def needs_care(party):
    return any(mon["status"] or mon["hp"] * 100 <= mon["max"] * 35 for mon in party)


class Routine:
    def __init__(self, mode, examples, target=None, level=None, slot=1, step_frames=12, via=()):
        self.slot = slot
        self.step_frames = step_frames
        self.mode = mode
        self.examples = examples
        self.destination = target
        self.waypoints = deque([*via, target])
        self.target = self.waypoints.popleft()
        self.level = level
        self.origin = None
        self.blocked = set()
        self.last_step = None
        self.opened = False
        self.confirmed = False
        self.save_prompts = []


    def decide(self, state):
        def known(name):
            return signature(state, name) in self.examples.get(name, [])

        field = state["field"]
        party = state["party"]
        if state["battle"]:
            if self.mode not in ("train", "fight") or state["flags"] not in (0, 4):
                return "戦闘を確認"
            if not party or needs_care(party) or not 0 < state["hp"] <= state["max"] <= 999:
                return "手持ちの状態を確認"
            if state["hp"] * 100 <= state["max"] * 35 or not state["uses"][self.slot-1]:
                return "HPまたはPPが不足"
            if known("fight"):
                return Input("A", "野生戦でたたかう")
            for cursor in range(1, 5):
                if not known(f"move{cursor}"):
                    continue
                if not state["moves"][self.slot-1]:
                    return "技の並びを確認"
                if cursor == self.slot:
                    return Input("A", f"確認済みの技{self.slot}を使う", delay=5)
                if (cursor-1) // 2 != (self.slot-1) // 2:
                    key = "Down" if self.slot > 2 else "Up"
                else:
                    key = "Right" if self.slot % 2 == 0 else "Left"
                return Input(key, f"技{self.slot}にカーソルを移動")
            return "戦闘画面を確認"
        if self.mode == "fight":
            return "戦闘終了または未開始"
        if self.mode == "talk":
            if state["locked"] and state["screen"]["arrow"]:
                return Input("B", "会話を読み進める", delay=1.5)
            return "会話の終了または選択肢を確認"
        if self.mode == "save":
            if any(known(name) for name in ("save_down", "save_select", "save_yes")):
                self.opened = True
            if self.confirmed and (not known("save_yes") or len(self.save_prompts) >= 2
                                   or signature(state, "save_yes") in self.save_prompts):
                return "レポートの保存結果を確認"
            if not self.opened and field and not state["locked"] and known("field"):
                self.opened = True
                return Input("Start", "レポートのためメニューを開く")
            if known("save_yes"):
                self.save_prompts.append(signature(state, "save_yes"))
                self.confirmed = True
                return Input("A", "レポートを保存", delay=9)
            if known("save_select"):
                return Input("A", "レポートを選択", delay=2)
            if known("save_down"):
                return Input("Down", "レポートへ移動")
            return "未登録のセーブ画面を確認"
        if party is None:
            return "手持ちの読み取りを確認"
        if self.mode == "heal":
            if self.confirmed:
                return "回復完了" if party and all(m["hp"] == m["max"] and not m["status"] for m in party) else "回復結果を確認"
            if known("heal_yes"):
                self.confirmed = True
                return Input("A", "受付で回復を依頼", delay=10)
            if state["locked"] and state["screen"]["arrow"]:
                return Input("B", "受付の会話を進める", delay=1.5)
            return "回復受付の画面を確認"
        if any(known(name) for name in ("save_down", "save_select", "save_yes", "heal_yes")):
            return "メニューを確認"
        if not field or state["locked"] or state["screen"]["arrow"] or not known("field"):
            return "移動を中断して画面を確認"
        pos = field["x"], field["y"]
        if self.origin is None:
            self.origin = field["map"], pos
        if self.origin[0] != field["map"]:
            return "別のマップに到着"
        if self.last_step:
            before, direction = self.last_step
            dx, dy = DIRECTIONS[direction]
            if pos == before:
                self.blocked.add(self.last_step)
            elif pos != (before[0] + dx, before[1] + dy):
                return "予定外の移動を確認"
        if self.mode == "train":
            if not party or needs_care(party):
                return "育成を止めて回復を確認"
            if party[0]["level"] >= self.level:
                return "目標レベル到達"
            if pos == self.destination:
                self.target = self.origin[1]
            elif pos == self.origin[1]:
                self.target = self.destination
        while self.mode == "walk" and pos == self.target and self.waypoints:
            self.target = self.waypoints.popleft()
        path = route(field, self.target, self.blocked)
        if path is None:
            return "通れる経路が見つかりません"
        if not path:
            return "目的地に到着"
        self.last_step = pos, path[0]
        return Input(path[0], f"目的地 {self.target} へ移動", self.step_frames, 0.45)
