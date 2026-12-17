from unittest.mock import patch
import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import HTTPServer
from urllib.parse import urlencode
import review_app

def request(port, method, path, body=None, origin=None):
    headers = {"Host": review_app.HOST}
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["Origin"] = origin or "http://" + review_app.HOST
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    result = (response.status, response.read().decode())
    conn.close()
    return result

class ReviewTests(unittest.TestCase):
    def test_history_outside_queue(self):
        journal = {"old": {"state": "uncertain", "account_id": "<id>"}}
        decisions = {"old": {"proposal": {"site": {"name": "<old>"}}}}
        with patch.object(review_app, "load_apply_log", return_value=journal), patch.object(review_app.os.path, "exists", return_value=False):
            page = review_app.page({"proposals": [], "unresolved": []}, decisions)
        self.assertIn("1 journal entries", page)
        self.assertIn("uncertain", page)
        self.assertIn("&lt;old&gt;", page)
        self.assertIn("&lt;id&gt;", page)
        self.assertNotIn("<form", page)
        self.assertIn('Current local queue: 0 field-update proposals; 0 manual investigations. An empty proposal queue does not mean the CRM is fully corrected.', page)
    def test_manual_findings_are_escaped_and_optional(self):
        original = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                queue = {"proposals": [], "unresolved": []}
                self.assertNotIn("Local investigation notes", review_app.page(queue, {}))
                with open("manual_findings.txt", "w", encoding="utf-8") as f:
                    f.write("<script>not a decision</script>")
                page = review_app.page(queue, {})
                self.assertIn("&lt;script&gt;not a decision&lt;/script&gt;", page)
                self.assertNotIn("<script>", page)
                self.assertIn("may be stale; not decisions", page)
                self.assertIn('<details><summary>Local investigation notes (may be stale; not decisions)</summary><pre>', page)
            finally:
                os.chdir(original)
    def test_manual_reason_counts(self):
        queue = {'proposals': [], 'unresolved': [{'site': {'name': 'a'}, 'reason': '<unsafe>'}, {'site': {'name': 'b'}, 'reason': '<unsafe>'}, {'site': {'name': 'c'}, 'reason': 'other'}]}
        with patch.object(review_app, 'load_apply_log', return_value={}), patch.object(review_app.os.path, 'exists', return_value=False):
            page = review_app.page(queue, {})
        self.assertIn('Counts are flags, not unique accounts.', page)
        self.assertIn('<li>&lt;unsafe&gt;: 2</li>', page)
        self.assertIn('<li>other: 1</li>', page)
        self.assertNotIn('<li><unsafe>', page)


    def test_chow_display_is_read_only(self):
        queue = {"proposals": [], "unresolved": []}
        plan = {"site": {"name": "<Site>"}, "note": "Concept only"}
        with patch("review_app.make_plans", return_value=[plan]) as make:
            page = review_app.page(queue, {})
        make.assert_called_once_with(queue)
        self.assertIn("&lt;Site&gt;", page)
        self.assertNotIn("<Site>", page)
        self.assertIn("not approval or API payload", page)
        self.assertNotIn("<form", page)


    def test_review_flow(self):
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(setattr, review_app, "HOST", review_app.HOST)
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            proposal = {"id": "fixture1", "site": {"name": "Test"}, "before": {"account_id": "1", "name": "Old"}, "match": {"reason": "fixture"}, "changes": {"name": "New"}}
            other = dict(proposal, id="fixture2")
            with open("proposals.json", "w") as f:
                json.dump({"proposals": [proposal, other], "unresolved": []}, f)
            server = HTTPServer(("127.0.0.1", 0), review_app.Handler)
            port = server.server_port
            review_app.HOST = "127.0.0.1:" + str(port)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                status, page = request(port, "GET", "/")
                assert status == 200 and "Old to <b>New</b>" in page
                valid = {"nonce": review_app.NONCE, "id": "fixture1", "decision": "approved"}
                open(".publishing", "w").close()
                status, page = request(port, "GET", "/")
                assert status == 500 and "successful refresh" in page
                status, page = request(port, "POST", "/decide", urlencode(valid))
                assert status == 400 and "Decision not saved" in page
                assert not os.path.exists("decisions.json")
                os.unlink(".publishing")

                assert request(port, "POST", "/decide", urlencode(valid), "http://evil.example")[0] == 403
                invalid = dict(valid, nonce="wrong")
                assert request(port, "POST", "/decide", urlencode(invalid))[0] == 400
                assert not os.path.exists("decisions.json")
                with open("apply_log.json", "w", encoding="utf-8") as f:
                    json.dump({"fixture1": {"state": "applied"}}, f)
                status, page = request(port, "GET", "/")
                assert status == 200 and "Apply journal (local): applied" in page
                assert 'name="id" value="fixture1"' not in page
                assert request(port, "POST", "/decide", urlencode(valid))[0] == 400
                assert not os.path.exists("decisions.json")
                with open("apply_log.json", "w", encoding="utf-8") as f:
                    json.dump({"fixture1": {"state": "<script>"}}, f)
                assert "&lt;script&gt;" in request(port, "GET", "/")[1]
                with open("apply_log.json", "w", encoding="utf-8") as f:
                    f.write("[]")
                assert request(port, "GET", "/")[0] == 500
                os.unlink("apply_log.json")
                assert request(port, "POST", "/decide", urlencode(valid))[0] == 303
                saved = review_app.load_decisions()
                assert saved["fixture1"]["status"] == "approved" and saved["fixture1"]["proposal"] == proposal
                assert os.stat("decisions.json").st_mode & 0o777 == 0o600
                assert request(port, "POST", "/decide", urlencode(valid))[0] == 400
                rejected = dict(valid, id="fixture2", decision="rejected")
                assert request(port, "POST", "/decide", urlencode(rejected))[0] == 303
                status, page = request(port, "GET", "/")
                assert status == 200 and "approved" in page and "rejected" in page
                assert 'name="decision"' not in page
                assert review_app.load_decisions()["fixture2"]["status"] == "rejected"
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
        print("Review app fixture tests passed")

if __name__ == "__main__":
    unittest.main()
