"""Timing fixtures use an in-memory database only."""
import sqlite3
import unittest
import race


def state(boot, fresh=True, badges=0, igt=0):
    return dict(boot=boot, fresh=fresh, inputs=0, badges=badges, igt=igt, field={"x": 2})


class TimingTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        race.setup(self.db)

    def test_trial(self):
        game = state("trial", False, 3, 1200)
        race.start(self.db, game, 10)
        race.sample(self.db, state("trial", False, 7, 1280), 16)
        race.sample(self.db, state("trial", False, 7, 1290), 18)
        result = race.report(self.db, state("trial", False, 7, 1300), 20)
        self.assertEqual(result["category"], "trial")
        self.assertEqual(result["igt"], 100)
        self.assertEqual(result["splits"], [dict(stage=2, real=6, igt=80, delta=None)])
        race.sample(self.db, state("trial", False, 255, 1400), 30, True)
        race.start(self.db, state("fresh"), 100)
        self.assertIsNone(race.report(self.db, now=101)["pb"])

    def test_pb(self):
        race.start(self.db, state("one"), 0)
        race.sample(self.db, state("one", badges=1, igt=300), 20)
        race.sample(self.db, state("one", badges=255, igt=3000), 200, True)
        race.start(self.db, state("two"), 500)
        race.sample(self.db, state("two", badges=1, igt=250), 518)
        report = race.report(self.db, now=520)
        self.assertEqual(report["splits"][0]["delta"], -2)
        self.assertEqual(report["estimate"], 198)
        self.assertIsNone(race.report(self.db, now=710)["estimate"])
        race.abandon(self.db, 720)
        self.assertEqual(race.report(self.db, now=900)["seconds"], 220)

    def test_guards(self):
        with self.assertRaises(ValueError):
            race.start(self.db, dict(state("a"), inputs=1), 1)
        race.start(self.db, state("a"), 5)
        with self.assertRaises(ValueError):
            race.start(self.db, state("b"), 6)
        race.sample(self.db, state("b", badges=255), 7)
        self.assertFalse(race.report(self.db, now=9)["splits"])
        with self.assertRaises(ValueError):
            race.sample(self.db, state("a"), 10, True)


if __name__ == "__main__":
    unittest.main()
