import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import apply_approved as app
import crm_snapshot
import demo
import proposal_queue
import scraper


class Review(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        tmp, self.client = demo.prepare()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, old)

    def find(self, city):
        return next(
            p
            for p in app.inventory()["items"]
            if p["site"] and p["site"]["city"] == city
        )

    def publish(self):
        rows = self.client.accounts()
        Path("crm_snapshot.json").write_text(
            json.dumps({"data": rows, "total": len(rows)})
        )

    def test_reject_has_no_network_and_survives_refresh(self):
        item = self.find("Toledo")
        api = Mock()
        app.decide(item["id"], "reject", api, "Not enough evidence")
        self.assertFalse(api.mock_calls)
        self.client.rows["A2"]["updated_at"] = "metadata refresh"
        self.publish()
        self.assertEqual(self.find("Toledo")["state"], "Rejected")
        with self.assertRaises(ValueError):
            app.decide(item["id"], "approve", api)
        self.assertFalse(api.mock_calls)

    def test_no_unknown_action_or_id(self):
        for pid, action in [
            ("unknown", "approve"),
            (self.find("Dayton")["id"], "patch"),
            (self.find("Canton")["id"], "approve"),
        ]:
            with self.assertRaises(ValueError):
                app.decide(pid, action, self.client)
        self.assertFalse(Path("review_log.json").exists())

    def test_rename_verified_and_decided_once(self):
        p = self.find("Dayton")
        entry = app.decide(p["id"], "approve", self.client)
        self.assertEqual(entry["state"], "Applied")
        self.assertEqual(entry["after"]["name"], p["site"]["name"])
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)
        self.publish()
        self.assertEqual(self.find("Dayton")["kind"], "Matched")
        self.assertEqual(len(app.inventory()["history"]), 1)

    def test_protected_transfer_creates_and_links_only(self):
        before = self.client.rows["A1"].copy()
        entry = app.decide(self.find("Erie")["id"], "approve", self.client)
        self.assertEqual(
            entry["after"], dict(before, chow_current_account=entry["created_id"])
        )
        self.assertEqual(entry["created"]["parent_id"], "P")
        self.assertEqual(entry["created"]["lifetime_revenue"], 0)
        self.publish()
        self.assertEqual(self.find("Erie")["state"], "Matched")

    def test_existing_successor_stops_approval(self):
        p = self.find("Erie")
        self.client.request("POST", data=p["create"])
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)
        self.assertFalse(self.client.rows["A1"]["chow_current_account"])

    def test_duplicate_survives_by_phone(self):
        p = self.find("Fort Wayne")
        self.assertEqual(p["kind"], "Duplicate")
        entry = app.decide(p["id"], "approve", self.client)
        self.assertEqual(entry["after"]["status"], "Inactive")
        self.assertEqual(entry["after"]["duplicate_of_account"], "A4")
        self.assertEqual(self.client.rows["A4"]["status"], "Active")
        self.publish()
        self.assertEqual(self.find("Fort Wayne")["state"], "Matched")

    def test_duplicate_requires_unique_phone_and_no_balances(self):
        self.client.rows["COPY"]["phone"] = self.client.rows["A4"]["phone"]
        self.publish()
        self.assertEqual(self.find("Fort Wayne")["state"], "Investigate")
        self.client.rows["COPY"].update(phone="555-010-2222", lifetime_revenue=40)
        self.publish()
        self.assertEqual(self.find("Fort Wayne")["state"], "Investigate")

    def test_create_and_refresh(self):
        p = self.find("Lansing")
        e = app.decide(p["id"], "approve", self.client)
        self.assertEqual(e["created"]["name"], p["site"]["name"])
        self.publish()
        self.assertEqual(self.find("Lansing")["state"], "Matched")

    def test_zero_ar_or_zero_revenue_allows_direct_move(self):
        for rev, ar in [(0, 35), (45, 0), (0, 0)]:
            self.client.rows["A5"].update(lifetime_revenue=rev, outstanding_ar=ar)
            self.publish()
            p = self.find("Columbus")
            self.assertEqual(p["changes"], {"parent_id": "P"})
            self.assertIsNone(p["create"])
        app.decide(p["id"], "approve", self.client)
        self.assertEqual(self.client.rows["A5"]["parent_id"], "P")

    def test_invalid_balances_block(self):
        for ar in [True, -2, None, "0", float("inf")]:
            self.assertIsNone(
                proposal_queue.finance(dict(lifetime_revenue=5, outstanding_ar=ar))
            )

    def test_live_billing_change_stops_write(self):
        p = self.find("Columbus")
        self.client.rows["A5"]["outstanding_ar"] = 2
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)
        self.assertEqual(self.client.rows["A5"]["parent_id"], "B")
        self.assertFalse(Path("review_log.json").exists())

    def test_listing_change_blocks(self):
        p = self.find("Dayton")
        self.client.sites[p["site"]["source_url"]]["name"] = "Changed"
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)
        self.assertFalse(Path("review_log.json").exists())

    def test_failed_link_keeps_successor_and_blocks_retry(self):
        p = self.find("Erie")
        transport = self.client.request

        def fail(method, *args, **kwargs):
            if method == "PATCH":
                raise OSError()
            return transport(method, *args, **kwargs)

        with patch.object(self.client, "request", side_effect=fail):
            with self.assertRaises(RuntimeError):
                app.decide(p["id"], "approve", self.client)
        e = app.inventory()["history"][0]
        self.assertIn(e["created_id"], self.client.rows)
        self.assertEqual(self.find("Erie")["state"], "Reconcile")
        self.publish()
        self.assertEqual(self.find("Erie")["state"], "Reconcile")
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)

    def test_lost_create_response_never_retried(self):
        p = self.find("Lansing")
        with patch.object(self.client, "request", side_effect=TimeoutError()):
            with self.assertRaises(RuntimeError):
                app.decide(p["id"], "approve", self.client)
        with self.assertRaises(ValueError):
            app.decide(p["id"], "approve", self.client)

    def test_readback_mismatch_marks_uncertain(self):
        p = self.find("Dayton")
        stale = self.client.rows["A0"].copy()
        with patch.object(self.client, "request", return_value=stale):
            with self.assertRaises(RuntimeError):
                app.decide(p["id"], "approve", self.client)
        self.assertEqual(self.find("Dayton")["state"], "Reconcile")

    def test_missing_child_is_flagged_without_moving_parent(self):
        sites = app.load("locations")[:-1]
        Path("locations.json").write_text(json.dumps(sites))
        del self.client.sites["practice:6"]
        p = next(i for i in app.inventory()["items"] if not i["site"])
        self.assertEqual(p["changes"]["status"], "Needs Review")
        self.assertEqual(set(p["changes"]), {"status", "note"})
        app.decide(p["id"], "approve", self.client)
        self.assertEqual(self.client.rows["A6"]["parent_id"], "P")

    def test_legacy_journal_blocks_new_writes(self):
        Path("apply_log.json").write_text('{"old":{"state":"uncertain"}}')
        with self.assertRaises(ValueError):
            app.inventory()


class Transport(unittest.TestCase):
    def response(self, status, body):
        data = io.BytesIO(json.dumps(body).encode())
        data.status = status
        return data

    def test_pagination_and_repeated_ids(self):
        def page(n, key):
            return self.response(200, dict(page=n, total=2, data=[{"account_id": key}]))

        with patch.object(crm_snapshot, "build_opener") as opener:
            opener.return_value.open.side_effect = [
                page(1, "a"),
                page(2, "b"),
                page(1, "a"),
                page(2, "a"),
            ]
            self.assertEqual(len(crm_snapshot.fetch_all("fixture")), 2)
            with self.assertRaises(ValueError):
                crm_snapshot.fetch_all("fixture")

    def test_create_and_link_contract(self):
        client = app.CRM("fixture")
        client.opener = Mock()
        client.opener.open.side_effect = [
            self.response(201, {"account_id": "N"}),
            self.response(200, {}),
            self.response(200, {"account_id": "O"}),
        ]
        row = client.request("POST", data={"name": "Fixture"})
        client.request("PATCH", "O", {"chow_current_account": row["account_id"]})
        client.request("GET", "O")
        calls = [c.args[0] for c in client.opener.open.call_args_list]
        self.assertEqual([c.method for c in calls], ["POST", "PATCH", "GET"])
        self.assertEqual(json.loads(calls[1].data), {"chow_current_account": "N"})
        self.assertEqual(calls[0].full_url, crm_snapshot.BASE)
        self.assertEqual(calls[1].full_url, crm_snapshot.BASE + "/O")

    def test_scraper_keeps_phone_and_both_offerings(self):
        page = """<h1>Facility</h1><dt>Address</dt><dd>1234 Test Dr<br>City, OH 43054</dd>
        <dt>Phone</dt><dd>(111) 222-3333</dd><dt>Care Offerings</dt><dd><span>Assisted Living</span><span>Memory Support</span></dd>"""
        with patch.object(scraper, "fetch", return_value=page):
            s = scraper.read_location("practice")
        self.assertEqual(s["phone"], "(111) 222-3333")
        self.assertEqual(len(s["care_offerings"]), 2)
        self.assertIsNone(proposal_queue.new_account(s, "P"))
