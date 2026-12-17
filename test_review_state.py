import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily
import review_app
import review_manifest
import review_state


class Reruns(unittest.TestCase):
    def setUp(self):
        self.site = dict(name="Bellhaven at Laurel", street="1 Main St", city="City",
                         state="OH", zip="12345", source_url="https://example.test/laurel",
                         care_offerings=["Assisted Living"])
        self.account = dict(account_id="A", name="Laurel House", billing_street="1 Main St",
                            billing_city="City", billing_state="OH", billing_zip="12345",
                            care_type="Assisted Living", parent_id="P", status="Active",
                            parent_name="Bellhaven Senior Living (Parent Account)")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def refresh(self):
        def sites():
            Path("locations.json").write_text(json.dumps([self.site]))
        def accounts(_):
            Path("crm_snapshot.json").write_text(json.dumps(dict(total=1, data=[self.account])))
        with patch.object(daily.scraper, "main", sites), patch.object(daily.crm_snapshot, "main", accounts):
            with contextlib.redirect_stdout(io.StringIO()):
                daily.build("fixture", self.root)
        return json.loads((self.root / "proposals.json").read_text())

    def test_rejected_rerun_and_material_change(self):
        p, = self.refresh()["proposals"]
        decision = {p["id"]: dict(status="rejected", proposal=p)}
        (self.root / "decisions.json").write_text(json.dumps(decision))
        self.account["updated_at"] = "later"
        q = self.refresh()
        self.assertFalse(q["proposals"])
        self.assertEqual(q["retained"][0]["id"], p["id"])
        self.site["name"] = "Laurel Center"
        self.assertNotEqual(self.refresh()["proposals"][0]["id"], p["id"])

    def test_invalid_history_prevents_publication(self):
        self.refresh()
        path = self.root / "proposals.json"
        original = path.read_bytes()
        (self.root / "decisions.json").write_text("[]")
        with self.assertRaises(ValueError):
            self.refresh()
        self.assertEqual(path.read_bytes(), original)

    def test_uncertain_across_ids(self):
        q = self.refresh()
        for state in ("uncertain", "inflight"):
            journal = {"other": dict(account_id="A", state=state)}
            self.assertFalse(review_state.partition(q, {}, journal)["proposals"])
            journal["other"]["account_id"] = "B"
            self.assertTrue(review_state.partition(q, {}, journal)["proposals"])

    def test_inventory_checks_snapshot_and_escapes(self):
        self.site["name"] = "Laurel <script>"
        self.refresh()
        with contextlib.chdir(self.root):
            handler = unittest.mock.Mock(headers={"Host": review_app.HOST}, path="/inventory")
            review_app.Handler.do_GET(handler)
            code, html = handler.respond.call_args.args
            self.assertEqual(code, 200)
            self.assertIn("&lt;script&gt;", html)
            self.assertNotIn("<script>", html)
            Path("candidates.json").write_text("[]")
            with self.assertRaises(ValueError):
                review_manifest.snapshot()

    def test_mapping_independent_of_identity(self):
        self.site["care_offerings"] = ["Memory Support"]
        self.assertIn("Memory Care", review_manifest.care(self.site, []))
        self.site["care_offerings"].append("Assisted Living")
        self.assertIn("Multiple", review_manifest.care(self.site, [self.account]))
        self.assertNotIn("care_type", self.refresh()["proposals"][0]["changes"])

    def test_duplicate_requires_name_and_parent(self):
        accounts = [dict(self.account, name=self.site["name"], account_id=i) for i in ("A", "B")]
        def category():
            return review_manifest.classify(self.site, accounts, [], [], "P")
        self.assertIn("Possible duplicate", category())
        accounts[0]["parent_id"] = "other"
        self.assertEqual(category(), "Multiple candidates")


    def test_zip_conflict_blocks_other_diffs(self):
        self.account["billing_zip"] = "12354"
        queue = self.refresh()
        self.assertFalse(queue["proposals"])
        self.assertIn("ZIP", queue["unresolved"][0]["reason"])

    def test_applied_id_suppressed_on_stale_snapshot(self):
        p, = self.refresh()["proposals"]
        (self.root / "apply_log.json").write_text(json.dumps({
            p["id"]: dict(state="applied", account_id="A")}))
        self.assertEqual(self.refresh()["proposals"], [])
