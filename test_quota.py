import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import gamectl
import quota


class QuotaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.log = self.folder / "usage"
        self.stop = self.folder / "stop"
        self.cap = quota.LIMITS["primary"][1]

    def report(self, short, week, at=1000, now=None):
        rates = dict(limit_id="codex",
                     primary=dict(used_percent=short, window_minutes=300, resets_at=at+400),
                     secondary=dict(used_percent=week, window_minutes=10080, resets_at=at+2000))
        row = dict(timestamp=datetime.fromtimestamp(at,timezone.utc).isoformat(),
                   type="event_msg",payload=dict(type="token_count",rate_limits=rates))
        with self.log.open("a") as f:
            f.write(json.dumps(row)+"\n"+'x'*66000+"\n")
        return quota.status(self.log, now or at)

    def test_thresholds(self):
        self.assertEqual(self.report(self.cap-3,77)["state"],"ok")
        self.assertEqual(self.report(self.cap-2,30)["state"],"save")
        self.assertEqual(self.report(10,78)["state"],"save")
        for a,b in ((self.cap,0),(0,80),(99,90)):
            self.assertEqual(self.report(a,b)["state"],"limit")

    def test_recovery(self):
        result = quota.check(self.folder,self.report(self.cap,80),1000)
        self.assertEqual(result["state"],"wait")
        self.assertTrue(self.stop.exists())
        self.assertEqual(quota.check(self.folder,self.report(0,0,1500),1500)["state"],"wait")
        self.assertEqual(quota.check(self.folder,self.report(0,0,2999),3001)["state"],"wait")
        self.assertTrue(quota.check(self.folder,self.report(1,1,3002),3002)["recovered"])
        self.assertFalse(self.stop.exists())

    def test_manual(self):
        self.stop.touch()
        self.assertEqual(quota.check(self.folder,self.report(0,0),1000)["state"],"stopped")
        self.stop.unlink()
        quota.check(self.folder,self.report(self.cap,0),1000)
        self.stop.write_text("")
        self.assertEqual(quota.check(self.folder,self.report(0,0,1600),1600)["state"],"stopped")
        self.assertTrue(self.stop.exists())

    def test_fail_closed(self):
        self.assertEqual(quota.status(self.log)["state"],"unknown")
        stale = self.report(0,0,1000,1301)
        self.assertEqual(stale["state"],"unknown")
        with self.assertRaises(RuntimeError):
            quota.guard(self.folder,stale)
        self.assertTrue(self.stop.exists())

    def test_no_controller_input(self):
        with patch.object(gamectl,"DATA",self.folder), patch.object(quota,"status",return_value=self.report(self.cap,4)), patch.object(gamectl.socket,"create_connection") as sock:
            with self.assertRaises(RuntimeError):
                gamectl.command("mgba-http.button.hold","A",9,1)
            sock.assert_not_called()
            self.assertTrue(self.stop.exists())
