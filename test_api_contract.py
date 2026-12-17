"""Transport fixtures only. No network or real credentials."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import apply_approved as app
import crm_snapshot


def response(status, obj):
    stream = io.BytesIO(json.dumps(obj).encode())
    stream.status = status
    return stream


class AccountTransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(contextlib.chdir(tmp.name))
        self.client = app.CRM("")
        self.client.opener = Mock()

    def test_list_route_and_unexpected_status(self):
        account = {"account_id": "ABC"}
        envelope = {"data": [account], "page": 1, "total": 1}
        opener = Mock()
        opener.open.side_effect = [response(200, envelope), response(206, envelope)]
        with patch.object(crm_snapshot, "build_opener", return_value=opener), \
                contextlib.redirect_stdout(io.StringIO()):
            crm_snapshot.main("fixture")
            req = opener.open.call_args.args[0]
            self.assertEqual(req.get_method(), "GET")
            self.assertEqual(req.full_url, crm_snapshot.BASE + "?page=1&page_size=50")
            saved = Path("crm_snapshot.json")
            self.assertEqual(json.loads(saved.read_text())["data"], [account])
            saved.write_text("preserve")
            with self.assertRaises(SystemExit):
                crm_snapshot.main("fixture")
            self.assertEqual(saved.read_text(), "preserve")

    def test_item_identity_and_status(self):
        self.client.opener.open.side_effect = [response(200, {"account_id": "B"}),
                                               response(202, {"account_id": "A"}),
                                               response(200, [])]
        for _ in range(3):
            with self.assertRaises(ValueError):
                self.client.get("A")

    def test_forbidden_methods_and_fields_never_sent(self):
        for method, data in [("POST", {}), ("GET", {}), ("DELETE", None),
                             ("PATCH", {}), ("PATCH", {"status": "Inactive"}),
                             ("PATCH", {"name": "New", "duplicate_of_account": "B"})]:
            with self.assertRaises(ValueError):
                self.client.request("A", method, data)
        self.client.opener.open.assert_not_called()

    def test_unexpected_patch_success_stays_uncertain(self):
        before = {"account_id": "A", "name": "Old", "status": "Active"}
        p = dict(id="p", kind="patch", before=before, changes={"name": "New"})
        Path("decisions.json").write_text(json.dumps({"p": dict(status="approved", proposal=p)}))
        Path("proposals.json").write_text(json.dumps({"proposals": [p]}))
        self.client.opener.open.side_effect = [response(200, before), response(201, {})]
        with self.assertRaises(RuntimeError):
            app.apply_one("p", self.client)
        self.assertEqual(app.read_json("apply_log.json")["p"]["state"], "uncertain")
        with self.assertRaises(ValueError):
            app.apply_one("p", self.client)
        calls = self.client.opener.open.call_args_list
        self.assertEqual([c.args[0].get_method() for c in calls], ["GET", "PATCH"])
        self.assertTrue(all(c.args[0].full_url == app.BASE + "/A" for c in calls))
