import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
import chow_plan

def fixture():
    site = {"name": "Example", "street": "1 Main", "city": "Town",
            "state": "OH", "zip": "12345", "care_offerings": ["Nursing"],
            "source_url": "https://example.test/site"}
    old = {"account_id": "old", "parent_id": "prior", "lifetime_revenue": 10,
           "outstanding_ar": 5, "chow_current_account": "", "duplicate_of_account": ""}
    case = {"site": site, "candidates": [{"score": 100, "account": old}],
            "reason": chow_plan.REASON}
    return {"parent_id": "new-parent", "unresolved": [case]}

class ChowPlanTests(unittest.TestCase):
    def test_preview_and_identity(self):
        queue = fixture()
        plan = chow_plan.make_plans(queue)[0]
        self.assertIsNone(plan['new_account_preview']['care_type'])
        self.assertIn('Care mapping is unresolved.', plan['note'])
        self.assertEqual(plan['site']['care_offerings'], ['Nursing'])
        self.assertEqual(plan["old_before"]["parent_id"], "prior")
        self.assertEqual(plan["new_account_preview"]["parent_id"], "new-parent")
        self.assertEqual(plan["old_link_after"]["chow_current_account"], "<verified new account ID>")
        self.assertEqual(plan["kind"], "chow_review_only")
        self.assertEqual(plan["id"], chow_plan.make_plans(queue)[0]["id"])
        queue["unresolved"][0]["site"]["name"] = "Changed"
        self.assertNotEqual(plan["id"], chow_plan.make_plans(queue)[0]["id"])

    def test_unsafe_fixtures_rejected(self):
        for mutation in ("ambiguous", "weak", "linked", "duplicate", "no_ar", "no_revenue"):
            q = fixture()
            case = q["unresolved"][0]
            old = case["candidates"][0]["account"]
            if mutation == "ambiguous":
                case["candidates"].append(copy.deepcopy(case["candidates"][0]))
            elif mutation == "weak":
                case["candidates"][0]["score"] = 70
            elif mutation == "linked":
                old["chow_current_account"] = "current"
            elif mutation == "duplicate":
                old["duplicate_of_account"] = "other"
            elif mutation == "no_ar":
                old["outstanding_ar"] = 0
            else:
                old["lifetime_revenue"] = 0
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                chow_plan.make_plans(q)

    def test_private_output_and_failed_refresh(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                Path("proposals.json").write_text(json.dumps(fixture()), encoding="utf-8")
                chow_plan.main()
                output = Path("chow_plans.json")
                original = output.read_bytes()
                self.assertEqual(output.stat().st_mode & 0o777, 0o600)
                q = fixture()
                q["unresolved"][0]["candidates"][0]["account"]["outstanding_ar"] = 0
                Path("proposals.json").write_text(json.dumps(q), encoding="utf-8")
                with self.assertRaises(ValueError):
                    chow_plan.main()
                self.assertEqual(output.read_bytes(), original)
                self.assertFalse(list(Path(".").glob(".chow-*")))
            finally:
                os.chdir(previous)

if __name__ == "__main__":
    unittest.main()
