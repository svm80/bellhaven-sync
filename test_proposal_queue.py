import unittest
from proposal_queue import generate, name_tokens

class NameGuardTests(unittest.TestCase):
    def plan(self, site_name, account_name, offerings="default", care="Assisted Living", city=None):
        account = {"account_id": "a", "name": account_name, "parent_id": "p",
                   "parent_name": "Bellhaven Senior Living (Parent Account)",
                   "status": "Active", "care_type": care,
                   "lifetime_revenue": 0, "outstanding_ar": 0}
        site = {'name': site_name, 'city': city, 'care_offerings': ['Assisted Living'] if offerings == 'default' else offerings}
        match = {"account": account, "score": 100, "reason": "exact street and ZIP"}
        return generate([{"site": site, "candidates": [match]}], [account])

    def test_unrelated_names_hold(self):
        result = self.plan("Bellhaven of Example Falls", "Examplebrook Manor Care Center")
        self.assertEqual(result["proposals"], [])
        self.assertIn("Names lack", result["unresolved"][0]["reason"])

    def test_generic_overlap_holds(self):
        result = self.plan("Bellhaven Senior Living", "Bellhaven Care Center")
        self.assertEqual(result["proposals"], [])
        self.assertIn("Names lack", result["unresolved"][0]["reason"])

    def test_distinctive_overlap_still_needs_review(self):
        result = self.plan("Bellhaven of Example Falls", "Bellhaven at Example Falls")
        self.assertEqual(len(result["proposals"]), 1)
        self.assertEqual(result["proposals"][0]["changes"]["name"], "Bellhaven of Example Falls")

    def test_missing_name_has_no_tokens(self):
        self.assertEqual(name_tokens(None), set())
        self.assertEqual(self.plan(None, "Examplebrook Manor")["proposals"], [])

    def test_care_mismatch_keeps_independent_name_only(self):
        result = self.plan("Bellhaven of Example Falls", "Bellhaven at Example Falls",
                           ["Short-Term Rehabilitation & Nursing"], "Skilled Nursing")
        self.assertEqual(result["proposals"][0]["changes"], {"name": "Bellhaven of Example Falls"})
        self.assertIn("Verify care mapping", result["unresolved"][0]["reason"])

    def test_multiple_and_invalid_offerings_hold(self):
        for offerings in ([], ["Assisted Living", "Memory Support"], None, "Assisted Living", [""]):
            with self.subTest(offerings=offerings):
                result = self.plan("Bellhaven of Example Falls", "Bellhaven of Example Falls", offerings)
                self.assertEqual(result["proposals"], [])
                self.assertIn("Verify care mapping", result["unresolved"][0]["reason"])

    def test_identical_single_care_needs_no_hold(self):
        result = self.plan("Bellhaven of Example Falls", "Bellhaven at Example Falls")
        self.assertEqual(result["unresolved"], [])

    def test_city_only_overlap_holds(self):
        result = self.plan("Bellhaven of Sampletown", "Lantern Field of Sampletown", city="Sampletown")
        self.assertEqual(result["proposals"], [])
        self.assertIn("Names lack", result["unresolved"][0]["reason"])

    def test_exact_name_with_city_is_not_held(self):
        result = self.plan("Bellhaven of Sampletown", "Bellhaven of Sampletown", city="Sampletown")
        self.assertEqual(result["unresolved"], [])

    def test_non_city_overlap_still_needs_review(self):
        result = self.plan("Bellhaven at Pinecone Bluff", "Bellhaven of Pinecone Bluff", city="Exampleton")
        self.assertEqual(len(result["proposals"]), 1)
    def test_unlinked_name_hints_ignore_billing_geography(self):
        account = {"account_id": "a", "name": "Bellhaven of Testford", "parent_id": "p", "parent_name": "Bellhaven Senior Living (Parent Account)", "status": "Active", "billing_city": "Elsewhere"}
        site = {"name": "Bellhaven of Testford", "city": "Testford", "source_url": "https://example.test/testford"}
        result = generate([{"site": site, "candidates": []}], [account])
        flag = next(x for x in result["unresolved"] if x.get("account") == account)
        self.assertEqual(flag["name_only_hints"], [{"site": site, "shared_name_tokens": ["testford"]}])
        self.assertIn("do not prove identity", flag["hint_limit"])
        self.assertEqual(result["proposals"], [])

    def test_generic_names_give_no_hint_or_absence_claim(self):
        account = {"account_id": "a", "name": "Bellhaven Senior Living", "parent_id": "p", "parent_name": "Bellhaven Senior Living (Parent Account)"}
        site = {"name": "Bellhaven Care Center"}
        result = generate([{"site": site, "candidates": []}], [account])
        flag = next(x for x in result["unresolved"] if x.get("account") == account)
        self.assertEqual(flag["name_only_hints"], [])
        self.assertIn("no hints do not prove absence", flag["hint_limit"])

    def test_equivalent_full_name_yields_name_only_review(self):
        site_name = "Bellhaven Rehabilitation & Nursing of Example City"
        result = self.plan(site_name, "Bellhaven Rehab and Nursing of Example City", city="Example City")
        self.assertEqual(len(result["proposals"]), 1)
        self.assertEqual(result["proposals"][0]["changes"], {"name": site_name})
        self.assertEqual(result["unresolved"], [])

    def test_equivalence_requires_full_ordered_name(self):
        from proposal_queue import equivalent_name
        self.assertTrue(equivalent_name("A Rehab & Nursing", "a rehabilitation and nursing"))
        for a, b in [(None, "A"), ("", ""), ("A Rehab", "A Rehab East"), ("A Rehab Nursing", "A Nursing Rehab")]:
            self.assertFalse(equivalent_name(a, b))
        result = self.plan("Bellhaven Rehabilitation & Nursing of Example City", "Bellhaven Rehab and Nursing of Example City East", city="Example City")
        self.assertEqual(result["proposals"], [])
        self.assertIn("Names lack", result["unresolved"][0]["reason"])

    def equivalent_case(self, parent="p", status="Active", score=100, extra=False, marker=None):
        root = {"account_id": "root", "parent_id": "p", "parent_name": "Bellhaven Senior Living (Parent Account)"}
        account = {"account_id": "a", "name": "Bellhaven Rehab and Nursing of Example City", "parent_id": parent, "parent_name": "Other", "status": status, "care_type": "Assisted Living", "lifetime_revenue": 0, "outstanding_ar": 0, "duplicate_of_account": marker}
        site = {"name": "Bellhaven Rehabilitation & Nursing of Example City", "city": "Example City", "care_offerings": ["Assisted Living"]}
        matches = [{"account": account, "score": score, "reason": "exact street and ZIP"}]
        if extra:
            matches.append({"account": {"account_id": "b"}, "score": 100, "reason": "exact street and ZIP"})
        return generate([{"site": site, "candidates": matches}], [root, account])

    def test_equivalence_does_not_enable_parent_change(self):
        result = self.equivalent_case(parent="other")
        self.assertEqual(result["proposals"], [])
        self.assertIn("Names lack", result["unresolved"][0]["reason"])

    def test_equivalence_preserves_candidate_and_state_gates(self):
        for kwargs in ({"score": 85}, {"extra": True}, {"status": "Inactive"}, {"marker": "old"}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.equivalent_case(**kwargs)["proposals"], [])
    def test_zip_discrepancy_is_review_only(self):
        account = {"account_id": "a", "name": "Bellhaven of Testport", "parent_id": "p", "parent_name": "Bellhaven Senior Living (Parent Account)", "status": "Active", "care_type": "Assisted Living", "billing_zip": "12343"}
        site = {"name": "Bellhaven of Testport", "city": "Testport", "zip": "12334", "care_offerings": ["Assisted Living"]}
        row = {"site": site, "candidates": [{"account": account, "score": 95, "reason": "exact street and city; check ZIP"}]}
        result = generate([row], [account])
        self.assertEqual(result["proposals"], [])
        self.assertEqual(result["unresolved"][0]["reason"], "Website ZIP differs from billing ZIP; verify address manually")
        self.assertEqual(result["unresolved"][0]["candidates"][0]["account"]["billing_zip"], "12343")
        account["billing_zip"] = " 12334 "
        self.assertEqual(generate([row], [account])["unresolved"], [])
        account["billing_zip"] = ""
        self.assertEqual(generate([row], [account])["unresolved"], [])
