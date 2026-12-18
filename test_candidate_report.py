import unittest

from candidate_report import direction_norm, rank


class DirectionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.site = {
            "name": "Bellhaven of Example",
            "street": "501 Sample Rd W",
            "city": "Example",
            "state": "OH",
            "zip": "12345",
            "care_offerings": ["Assisted Living"],
            "source_url": "https://example.test/site",
        }
        self.account = {
            "account_id": "a1",
            "name": "Bellhaven of Example",
            "billing_street": "501 Sample Road West",
            "billing_city": "Example",
            "billing_state": "OH",
            "billing_zip": "12345",
            "parent_id": "p1",
            "parent_name": "Bellhaven Senior Living (Parent Account)",
            "status": "Active",
            "care_type": "Assisted Living",
            "lifetime_revenue": 0,
            "outstanding_ar": 0,
            "chow_current_account": "",
            "duplicate_of_account": "",
        }

    def test_suffix_direction_is_review_only(self):
        result = rank(self.site, self.account)
        self.assertEqual(
            result, (85, "direction-normalized street and ZIP; verify identity")
        )

    def test_prefix_direction(self):
        self.site["street"] = "334 NW Mockingbird Street"
        self.account["billing_street"] = "334 Northwest Mockingbird St"
        self.assertEqual(rank(self.site, self.account)[0], 85)
        self.assertIn("direction-normalized", rank(self.site, self.account)[1])

    def test_different_directions_and_numbers_are_not_normalized_matches(self):
        for other in ("501 Sample Road East", "502 Sample Road West"):
            self.account["billing_street"] = other
            result = rank(self.site, self.account)
            self.assertTrue(result is None or "direction-normalized" not in result[1])

    def test_geography_and_exact_match(self):
        self.account["billing_zip"] = "99999"
        self.assertIn("check ZIP", rank(self.site, self.account)[1])
        self.account["billing_state"] = "MI"
        self.assertIsNone(rank(self.site, self.account))
        self.account["billing_state"] = "OH"
        self.account["billing_zip"] = "12345"
        self.account["billing_street"] = self.site["street"]
        self.assertEqual(rank(self.site, self.account)[0], 100)

    def test_empty_and_unit_boundary(self):
        self.assertEqual(direction_norm(None), "")
        self.assertNotEqual(
            direction_norm("501 Sample Rd W Apt 2"),
            direction_norm("501 Sample Road West Apt 2"),
        )


if __name__ == "__main__":
    unittest.main()
