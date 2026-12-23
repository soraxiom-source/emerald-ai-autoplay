import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import routes
import gamectl
from test_pilot import sample
from pilot import Routine, teach


def state(x, area="1.0"):
    s = sample(x)
    s["field"]["map"] = area
    return dict(s, boot="new", trial=True)


class RoutesTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = state(0), state(1), state(2, "2.0")
        self.steps = [dict(key="Right", frames=12, delay=.45, start=gamectl.checkpoint(a),
                           end=gamectl.checkpoint(b)) for a,b in [(self.a,self.b),(self.b,self.c)]]
        self.graph = routes.build(self.steps, 1)
        self.goal = ("2.0",2,0)

    def test_route_filters(self):
        first = self.steps[0]
        for bad in [dict(first,key="A"), dict(first,end=[None,True,True,1])]:
            self.assertFalse(routes.build([bad],1))
        self.assertFalse(routes.build([first,dict(first,end=first["start"])],1))
        self.assertIsNone(routes.plan(self.graph,self.goal,("1.0",0,0)))

    def test_cross_map(self):
        for end, count in [(self.c,2), (dict(self.b,battle=True),1)]:
            with TemporaryDirectory() as folder, patch.object(gamectl,"DATA",Path(folder)), \
                    patch.object(routes,"history",return_value=self.graph), \
                    patch.object(gamectl,"verify",return_value="BPEJ"), \
                    patch.object(gamectl,"summary",side_effect=[self.a,self.a,end if count==1 else self.b,self.b,end]), \
                    patch.object(gamectl,"log_step"), patch.object(gamectl,"command") as send:
                self.assertEqual(gamectl.travel(self.goal,32)[1],count)
                self.assertEqual(send.call_count,count)
                (Path(folder)/"stop").touch()
                with self.assertRaises(RuntimeError):
                    gamectl.travel(self.goal,32)

    def test_via(self):
        examples = {}
        teach(sample(), "field", examples)
        walk = Routine("walk",examples,(0,0),via=[(2,0)])
        self.assertEqual([walk.decide(sample(x)).key for x in (0,1,2,1)],
                         ["Right","Right","Left","Left"])
        self.assertEqual(walk.decide(sample()),"目的地に到着")

    def test_two_distinct_prompts(self):
        examples = {}
        save = Routine("save",examples)
        s = dict(sample(), locked=True)
        for i in range(3):
            s["screen"]["prompt"] = i
            teach(s, "save_yes",examples)
            action = save.decide(s)
            if i < 2:
                self.assertEqual(action.key,"A")
            else:
                self.assertIsInstance(action,str)
