"""Only synthetic states and a temporary directory. Never connect to the player."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import chart
import gamectl as ctl
from pilot import teach
from test_pilot import sample


class ChartTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(ctl, "DATA", self.tmp))
        stack.enter_context(patch.object(ctl.socket,"create_connection",side_effect=AssertionError("socket")))
        stack.enter_context(patch.object(ctl.quota, "status",return_value={"state":"ok"}))
        self.examples = {}
        teach(sample(), "field", self.examples)
        self.plan = [dict(mode="walk",map="1.0",to=[x,0]) for x in (1,2)]

    def test_route(self):
        ctl.examples_path().write_text(json.dumps(self.examples))
        states = [(sample(x), x) for x in (0,0,0,1,1,1,1,1,2,2)]
        with patch.object(ctl, "read_state",side_effect=states), patch.object(ctl,"command") as send, patch.object(ctl,"log_step"):
            self.assertEqual(chart.run(self.plan,self.examples),("予定区間を完了",2,2))
            self.assertEqual(send.call_count,2)

    def test_unknown_battle(self):
        state = dict(sample(), battle=True, flags=12, field=None)
        with patch.object(ctl,"read_state",side_effect=[(sample(),0),(state,1)]), patch.object(chart,"perform",return_value=("戦闘を確認",1)) as send:
            self.assertEqual(chart.run(self.plan,self.examples),("戦闘を確認",1,0))
            self.assertEqual(send.call_count,1)

    def test_unregistered_save(self):
        with patch.object(ctl,"read_state",return_value=(sample(),0)),patch.object(chart,"perform") as send:
            self.assertEqual(chart.run([dict(mode="save")],self.examples)[1],0)
            send.assert_not_called()

    def test_quota_save(self):
        self.examples.update(save_select=[[1]],save_yes=[[2]])
        with patch.object(ctl.quota,"status",return_value=dict(state="save")),patch.object(ctl,"read_state",return_value=(sample(),0)),patch.object(chart,"perform",return_value=("保存未確認",1)) as send:
            self.assertEqual(chart.run(self.plan,self.examples)[1],1)
            send.assert_called_once_with({},"save",128)

    def test_stop_and_session(self):
        path = self.tmp/"plan.json"
        path.write_text(json.dumps(self.plan))
        with patch.object(ctl,"verify",return_value="BPEJ"),patch.object(ctl,"summary",return_value=dict(trial=False,fresh=False)):
            with self.assertRaises(RuntimeError):
                chart.main(path)
        self.assertTrue((self.tmp/"stop").exists())
        with self.assertRaises(SystemExit):
            chart.main(path)
        self.assertEqual(chart.AI_CALL_LIMIT,0)
