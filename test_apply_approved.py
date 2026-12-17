import json
import os
import tempfile
import unittest
import apply_approved as app

class FakeCRM:
    def __init__(self, before, fail=False):
        self.account = dict(before)
        self.calls = 0
        self.fail = fail
        self.parent = {"account_id": "B", "name": "Bellhaven Senior Living (Parent Account)", "status": "Active"}

    def get(self, account_id):
        return dict(self.account if account_id == self.account["account_id"] else self.parent)

    def patch(self, account_id, changes):
        self.calls += 1
        self.account.update(changes)
        if self.fail:
            raise TimeoutError("simulated lost response")

class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.temp = tempfile.TemporaryDirectory()
        os.chdir(self.temp.name)
        self.before = {"account_id": "ABC123", "name": "Old", "parent_id": "A", "status": "Active", "duplicate_of_account": "", "chow_current_account": "", "lifetime_revenue": 0, "outstanding_ar": 0}
        self.p = {"id": "test1", "kind": "patch", "before": self.before, "changes": {"name": "New"}}
        self.client = FakeCRM(self.before)
        self.write_fixture()

    def tearDown(self):
        os.chdir(self.old)
        self.temp.cleanup()

    def write_fixture(self, status="approved", reviewed=None):
        with open("proposals.json", "w") as f:
            json.dump({"proposals": [self.p]}, f)
        with open("decisions.json", "w") as f:
            json.dump({"test1": {"status": status, "proposal": self.p if reviewed is None else reviewed}}, f)

    def test_retained_approval_still_requires_exact_evidence(self):
        with open("proposals.json", "w") as f:
            json.dump({"proposals": [], "retained": [self.p]}, f)
        self.assertEqual(app.approved_proposal("test1"), self.p)
        self.before["phone"] = "changed"
        with open("proposals.json", "w") as f:
            json.dump({"proposals": [], "retained": [self.p]}, f)
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)

    def test_prior_uncertainty_blocks_new_id(self):
        app.save_journal({"earlier": {"account_id": "ABC123", "state": "uncertain"}})
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)

    def test_care_write_disabled(self):
        self.p["changes"] = {"care_type": "Skilled Nursing"}
        self.write_fixture()
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)

    def test_success_and_no_retry(self):
        app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(self.client.account["name"], "New")
        self.assertEqual(app.read_json("apply_log.json")["test1"]["state"], "applied")
        self.assertEqual(os.stat("apply_log.json").st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 1)

    def test_rejected_and_mismatched_review_blocked(self):
        self.write_fixture(status="rejected")
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.write_fixture(reviewed={})
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)

    def test_stale_live_state_blocked(self):
        self.client.account["name"] = "Changed elsewhere"
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
        self.assertFalse(os.path.exists("apply_log.json"))

    def test_parent_sop(self):
        self.p["changes"] = {"parent_id": "B"}
        self.before["lifetime_revenue"] = 5
        self.before["outstanding_ar"] = 1
        self.write_fixture()
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
        self.before["outstanding_ar"] = 0
        self.client = FakeCRM(self.before)
        self.write_fixture()
        app.apply_one("test1", self.client)
        self.assertEqual(self.client.account["parent_id"], "B")

    def test_uncertain_response_not_retried(self):
        self.client = FakeCRM(self.before, fail=True)
        with self.assertRaises(RuntimeError):
            app.apply_one("test1", self.client)
        self.assertEqual(app.read_json("apply_log.json")["test1"]["state"], "uncertain")
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 1)

    def test_unallowed_field_blocked(self):
        self.p["changes"] = {"status": "Inactive"}
        self.write_fixture()
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
    def test_target_parent_preflight(self):
        self.p["changes"] = {"parent_id": "B"}
        self.write_fixture()
        valid = dict(self.client.parent)
        for key, bad in (("status", "Inactive"), ("name", "Other"), ("account_id", "C")):
            with self.subTest(key=key):
                self.client.parent = dict(valid)
                self.client.parent[key] = bad
                with self.assertRaises(ValueError):
                    app.apply_one("test1", self.client)
                self.assertEqual(self.client.calls, 0)
                self.assertFalse(os.path.exists("apply_log.json"))

    def test_status_change_is_disabled(self):
        self.p["changes"] = {"status": "Needs Review"}
        self.write_fixture()
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
        self.assertFalse(os.path.exists("apply_log.json"))

    def test_status_cannot_combine_with_other_changes(self):
        self.p["changes"] = {"status": "Needs Review", "name": "New"}
        self.write_fixture()
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
        self.assertFalse(os.path.exists("apply_log.json"))

    def test_stale_status_blocks_patch(self):
        self.p["changes"] = {"name": "New"}
        self.write_fixture()
        self.client.account["status"] = "Inactive"
        with self.assertRaises(ValueError):
            app.apply_one("test1", self.client)
        self.assertEqual(self.client.calls, 0)
        self.assertFalse(os.path.exists("apply_log.json"))


if __name__ == "__main__":
    unittest.main()
