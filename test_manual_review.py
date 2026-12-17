import http.client
import json
import os
import stat
import tempfile
import threading
import unittest
from http.server import HTTPServer
from urllib.parse import urlencode

import manual_review as m
import review_app as app

class ManualReviewTests(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, old)
        os.chdir(temp.name)
        self.case = {"reason": m.REASON, "account": {"name": "<Example>", "account_id": "x"}}
        self.queue = {"proposals": [], "unresolved": [self.case]}
        with open("proposals.json", "w", encoding="utf-8") as f:
            json.dump(self.queue, f)
        self.cid = m.case_id(self.case)

    def test_local_append_and_validation(self):
        self.assertFalse(os.path.exists(m.PATH))
        for cid, outcome, source, evidence in [
                ("wrong", "hold", "source", "sufficient evidence"),
                (self.cid, "delete", "source", "sufficient evidence"),
                (self.cid, "hold", "x", "sufficient evidence"),
                (self.cid, "hold", "source", "short")]:
            with self.assertRaises(ValueError):
                m.record(self.queue, cid, outcome, source, evidence)
        self.assertFalse(os.path.exists(m.PATH))
        m.record(self.queue, self.cid, "hold", "source", "sufficient evidence")
        m.record(self.queue, self.cid, "current", "new source", "new evidence text")
        records = m.load()[self.cid]
        self.assertEqual([r["outcome"] for r in records], ["hold", "current"])
        self.assertEqual(records[0]["case"], self.case)
        self.assertEqual(stat.S_IMODE(os.stat(m.PATH).st_mode), 0o600)
        self.assertFalse(os.path.exists("decisions.json"))
        self.assertFalse(os.path.exists("apply_log.json"))

    def test_scope_staleness_and_render(self):
        other = {"reason": m.REASON, "site": {"name": "Site only"}}
        self.assertFalse(m.eligible(other))
        self.assertFalse(m.eligible({"reason": m.REASON, "account": {}}))
        changed = {"reason": m.REASON, "account": {"name": "<Example>", "account_id": "y"}}
        self.assertNotEqual(m.case_id(changed), self.cid)
        with self.assertRaises(ValueError):
            m.record({"unresolved": [changed]}, self.cid, "hold", "source", "evidence text")
        with self.assertRaises(ValueError):
            m.record({"unresolved": [self.case, self.case]}, self.cid, "hold", "source", "evidence text")
        self.assertNotIn("<form", m.render(other, {}, "nonce"))
        m.record(self.queue, self.cid, "hold", "<script>", "evidence <b>text</b>")
        page = app.page({"proposals": [], "unresolved": []}, {})
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertIn("not CRM state", page)

    def test_invalid_ledger_fails_closed(self):
        with open(m.PATH, "w", encoding="utf-8") as f:
            json.dump({"bad": {}}, f)
        with self.assertRaises(ValueError):
            m.load()
        with self.assertRaises(ValueError):
            m.record(self.queue, self.cid, "hold", "source", "evidence text")

    def test_http_guards_and_history(self):
        old_host = app.HOST
        server = HTTPServer(("127.0.0.1", 0), app.Handler)
        app.HOST = "127.0.0.1:" + str(server.server_port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(setattr, app, "HOST", old_host)
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        fields = {"nonce": app.NONCE, "id": self.cid, "outcome": "hold",
                  "source": "source", "evidence": "substantive evidence"}
        def post(values, origin, content_type="application/x-www-form-urlencoded"):
            c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            c.request("POST", "/manual", urlencode(values), {"Host": app.HOST, "Origin": origin, "Content-Type": content_type})
            r = c.getresponse()
            status = r.status
            r.read()
            c.close()
            return status
        origin = "http://" + app.HOST
        self.assertEqual(post(fields, "http://evil.invalid"), 403)
        self.assertEqual(post(dict(fields, nonce="wrong"), origin), 400)
        self.assertEqual(post(dict(fields, id="stale"), origin), 400)
        self.assertEqual(post(dict(fields, evidence="short"), origin), 400)
        self.assertEqual(post(fields, origin, "text/plain"), 400)
        with open(".publishing", "w") as f:
            f.write("incomplete")
        self.assertEqual(post(fields, origin), 400)
        os.unlink(".publishing")
        self.assertFalse(os.path.exists(m.PATH))
        self.assertEqual(post(fields, origin), 303)
        self.assertEqual(post(dict(fields, outcome="not_current", evidence="new evidence text"), origin), 303)
        self.assertEqual(len(m.load()[self.cid]), 2)
        self.assertFalse(os.path.exists("decisions.json"))
        self.assertFalse(os.path.exists("apply_log.json"))
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        c.request("GET", "/", headers={"Host": app.HOST})
        r = c.getresponse()
        page = r.read().decode("utf-8")
        c.close()
        self.assertEqual(r.status, 200)
        self.assertIn("Latest local assertion", page)
        self.assertIn("&lt;Example&gt;", page)
        self.assertIn("No CRM action is generated", page)
    def test_site_hold_only(self):
        case = {"reason": "ambiguous identity", "site": {"name": "<Site>"}}
        queue = {"unresolved": [case]}
        cid = m.case_id(case)
        self.assertTrue(m.eligible(case))
        self.assertEqual(m.outcomes_for(case), ("hold",))
        for outcome in ("current", "not_current"):
            with self.assertRaises(ValueError):
                m.record(queue, cid, outcome, "source", "substantive evidence")
        self.assertFalse(os.path.exists(m.PATH))
        m.record(queue, cid, "hold", "source", "substantive evidence")
        self.assertEqual(m.load()[cid][-1]["case"], case)
        page = m.render(case, m.load(), "nonce")
        self.assertIn('value="hold"', page)
        self.assertNotIn('value="current"', page)
        self.assertNotIn('value="not_current"', page)
        self.assertIn("&lt;Site&gt;", page)
        self.assertFalse(m.eligible({"reason": "ambiguous", "site": {"name": " "}}))
