from unittest.mock import Mock
import review_app
import apply_approved
from publication_guard import read_guard
import contextlib
import fcntl
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily

def write(name):
    Path(name).write_text("new", encoding="utf-8")

class DailyTests(unittest.TestCase):
    def test_consumers_refuse_interrupted_publication(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        (self.root / ".publishing").touch()
        with self.assertRaises(OSError):
            review_app.load_queue()
        with self.assertRaises(OSError):
            apply_approved.approved_proposal("fixture")
        client = Mock()
        with self.assertRaises(OSError):
            apply_approved.apply_one("fixture", client)
        client.get.assert_not_called()
        client.patch.assert_not_called()


    def test_interrupted_publish_blocks_and_recovers(self):
        original_replace = os.replace
        def fail_second(src, dst):
            if Path(dst).name == "crm_snapshot.json":
                raise OSError("fixture interruption")
            return original_replace(src, dst)
        with contextlib.ExitStack() as stack:
            for stage in self.stages(lambda token: write("crm_snapshot.json")):
                stack.enter_context(stage)
            with patch.object(daily.os, "replace", side_effect=fail_second):
                with self.assertRaises(OSError):
                    daily.build("fixture", self.root)
            self.assertTrue((self.root / ".publishing").exists())
            with self.assertRaises(OSError):
                with read_guard(self.root):
                    pass
            daily.build("fixture", self.root)
        self.assertFalse((self.root / ".publishing").exists())
        with read_guard(self.root):
            self.assertEqual((self.root / "proposals.json").read_text(), "new")

    def test_reader_blocked_by_refresh_lock(self):
        with (self.root / ".daily.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                with read_guard(self.root):
                    pass


    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in daily.OUTPUTS:
            (self.root / name).write_text("old", encoding="utf-8")
        (self.root / "decisions.json").write_text("keep", encoding="utf-8")

    def stages(self, snapshot):
        return (
            patch.object(daily.scraper, "main", side_effect=lambda: write("locations.json")),
            patch.object(daily.crm_snapshot, "main", side_effect=snapshot),
            patch.object(daily.candidate_report, "main", side_effect=lambda: write("candidates.json")),
            patch.object(daily.proposal_queue, "main", side_effect=lambda history_root: write("proposals.json")),
        )

    def test_success_preserves_decisions_and_restores_cwd(self):
        before = Path.cwd()
        def snapshot(token):
            self.assertEqual(token, "fixture")
            write("crm_snapshot.json")
        with contextlib.ExitStack() as stack:
            for stage in self.stages(snapshot):
                stack.enter_context(stage)
            daily.build("fixture", self.root)
        self.assertEqual(Path.cwd(), before)
        for name in ("locations.json", "crm_snapshot.json", "candidates.json", "proposals.json"):
            self.assertEqual((self.root / name).read_text(), "new")
        self.assertEqual((self.root / "decisions.json").read_text(), "keep")
        self.assertFalse(any(p.is_dir() for p in self.root.glob(".daily-*")))

    def test_stage_failure_keeps_previous_outputs(self):
        def fail(token):
            raise RuntimeError("fixture failure")
        with contextlib.ExitStack() as stack:
            for stage in self.stages(fail):
                stack.enter_context(stage)
            with self.assertRaises(RuntimeError):
                daily.build("fixture", self.root)
        for name in daily.OUTPUTS:
            self.assertEqual((self.root / name).read_text(), "old")
        self.assertEqual((self.root / "decisions.json").read_text(), "keep")

    def test_busy_lock_stops_before_network(self):
        with (self.root / ".daily.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(daily.scraper, "main") as scraper:
                with self.assertRaises(BlockingIOError):
                    daily.build("fixture", self.root)
                scraper.assert_not_called()

if __name__ == "__main__":
    unittest.main()
