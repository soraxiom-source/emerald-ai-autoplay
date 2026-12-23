"""Offline policy checks. No ROM, emulator, socket, or actual save is used."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import gamectl
from pilot import Routine, teach


def sample(x=0, y=0):
    return dict(callback=1, battle=False, locked=False,
                party=[dict(hp=20, max=20, level=5, status=0)],
                field=dict(map="1.0", x=x, y=y, facing=2, grid=["...", ".#.", "..."]),
                screen=dict(arrow=False, menu=0, command=0, move=0, choices=0, prompt=0))


class OfflineTest(unittest.TestCase):
    def setUp(self):
        self.examples = {}
        teach(sample(), "field", self.examples)

    def test_walk(self):
        walk = Routine("walk", self.examples, (2, 0))
        self.assertEqual(walk.decide(sample()).key, "Right")
        self.assertEqual(walk.decide(sample()).key, "Down")
        other = sample()
        other["field"]["map"] = "2.0"
        self.assertEqual(walk.decide(other), "別のマップに到着")
        self.assertIsInstance(Routine("walk", {}, (2, 0)).decide(sample()), str)
        self.assertIsInstance(Routine("walk", self.examples, (1, 1)).decide(sample()), str)

    def test_train(self):
        train = Routine("train", self.examples, (1, 0), 6)
        self.assertEqual(train.decide(sample()).key, "Right")
        self.assertEqual(train.decide(sample(1)).key, "Left")
        self.assertEqual(train.decide(sample()).key, "Right")
        state = sample(1)
        state["party"][0]["level"] = 6
        self.assertEqual(train.decide(state), "目標レベル到達")

    def test_wild(self):
        fight = Routine("fight", self.examples)
        state = dict(sample(), battle=True, flags=0, hp=18, max=20, uses=[6,9,0,0], moves=[33,45,0,0])
        self.assertIsInstance(fight.decide(state), str)
        teach(state, "fight", self.examples)
        self.assertEqual(fight.decide(state).key, "A")
        state["screen"]["command"] = 1
        teach(state, "move1", self.examples)
        self.assertEqual(fight.decide(state).key, "A")
        self.assertEqual(fight.decide(dict(state, flags=4)).key, "A")
        for change in [dict(flags=12), dict(hp=7), dict(uses=[0,9,0,0]), dict(flags=8), dict(flags=1), dict(moves=[45,33,0,0])]:
            self.assertIsInstance(fight.decide(dict(state, **change)), str)

    def test_selected_move(self):
        state = dict(sample(), battle=True, flags=0, hp=18, max=20, uses=[0,8,0,0], moves=[33,55,0,0])
        fight = Routine("fight", self.examples, slot=2)
        teach(state, "move1", self.examples)
        self.assertEqual(fight.decide(state).key, "Right")
        state["screen"]["move"] = 42
        self.assertIsInstance(fight.decide(state), str)
        teach(state, "move2", self.examples)
        self.assertEqual(fight.decide(state).key, "A")
        state["uses"][1] = 0
        self.assertIsInstance(fight.decide(state), str)

    def test_dialogue_and_healing(self):
        state = dict(sample(), locked=True)
        talk = Routine("talk", self.examples)
        self.assertIsInstance(talk.decide(state), str)
        state["screen"]["arrow"] = True
        self.assertEqual(talk.decide(state).key, "B")
        state["screen"]["arrow"] = False
        teach(state, "heal_yes", self.examples)
        heal = Routine("heal", self.examples)
        self.assertEqual(heal.decide(state).key, "A")
        self.assertEqual(heal.decide(state), "回復完了")
        with self.assertRaises(ValueError):
            teach(state, "save_yes", self.examples)

    def test_save(self):
        save = Routine("save", self.examples)
        self.assertEqual(save.decide(sample()).key, "Start")
        state = dict(sample(), locked=True)
        self.assertIsInstance(save.decide(state), str)
        for i, (name, key) in enumerate([("save_down","Down"), ("save_select","A"), ("save_yes","A")]):
            state["screen"].update(menu=i, prompt=i)
            teach(state, name, self.examples)
            self.assertEqual(save.decide(state).key, key)
        self.assertIsInstance(save.decide(state), str)

    def test_replay_stops_at_unexpected_battle(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(gamectl, "DATA", Path(folder)):
            with patch.object(gamectl, "summary", side_effect=[dict(sample(x), boot="old") for x in (1, 2)]):
                for x in (0, 1):
                    gamectl.log_step("移動", "Right", 12, 0.45, sample(x))
            battle = dict(sample(1), battle=True, boot="new")
            with patch.object(gamectl, "summary", side_effect=[sample(), battle, battle]), patch.object(gamectl, "command") as send:
                gamectl.replay(1, 4)
                send.assert_called_once_with("mgba-http.button.hold", "Right", 12, 0.45)

    def test_loop(self):
        args = SimpleNamespace(action="auto", mode="walk", to=[2, 0], limit=8, level=None, slot=1, step_frames=12)
        with tempfile.TemporaryDirectory() as folder, patch.object(gamectl, "DATA", Path(folder)):
            gamectl.examples_path().write_text(json.dumps(self.examples))
            states = [(sample(x), x) for x in (0,0,1,1,2)]
            with patch.object(gamectl, "read_state", side_effect=states), patch.object(gamectl, "summary", return_value=dict(sample(), boot="trial")), patch.object(gamectl, "command") as send:
                gamectl.automate(args)
                self.assertEqual(send.call_count, 2)
                self.assertEqual(gamectl.journal()["routine"]["reason"], "目的地に到着")
                (Path(folder) / "stop").touch()
                with self.assertRaises(RuntimeError):
                    gamectl.automate(args)
                self.assertEqual(send.call_count, 2)


if __name__ == "__main__":
    unittest.main()
