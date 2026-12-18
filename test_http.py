"""Exercise the real handler without opening a socket or using a token."""

import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from demo import prepare
from review_app import NONCE, Handler


class HTTPReview(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        tmp, client = prepare()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, old)
        self.server = SimpleNamespace(
            host="127.0.0.1:8766", demo=True, client=client, map_token=""
        )

    def request(self, path, data=None, origin="http://127.0.0.1:8766", nonce=NONCE):
        sock = Mock()
        body = json.dumps(data).encode() if data else b""
        lines = [
            f"{'POST' if data else 'GET'} {path} HTTP/1.0",
            f"Host: {self.server.host}",
            f"Origin: {origin}",
            f"X-Review: {nonce}",
            "Content-Type: application/json",
            f"Content-Length: {len(body)}",
            "",
            "",
        ]
        sock.makefile.return_value = io.BytesIO("\r\n".join(lines).encode() + body)
        Handler(sock, ("127.0.0.1", 3000), self.server)
        head, body = b"".join(c.args[0] for c in sock.sendall.call_args_list).split(
            b"\r\n\r\n", 1
        )
        return int(head.split()[1]), json.loads(body)

    def test_browser_cannot_choose_patch_or_change_origin(self):
        body = {"id": "no", "action": "approve", "token": "", "comment": ""}
        self.assertEqual(
            self.request("/api/decision", body, "https://outside.invalid")[0], 403
        )
        self.assertEqual(self.request("/api/decision", body, nonce="wrong")[0], 403)
        self.assertEqual(self.request("/api/decision", dict(body, changes={}))[0], 400)
        self.assertEqual(self.request("/../crm_snapshot.json")[0], 404)

    def test_end_to_end_fixture(self):
        code, q = self.request("/api/review")
        self.assertEqual(code, 200)
        self.assertTrue(q["demo"])
        for item, action, state in zip(
            q["items"], ["approve", "reject"], ["Applied", "Rejected"]
        ):
            body = {
                "id": item["id"],
                "action": action,
                "token": "",
                "comment": "Fixture",
            }
            code, result = self.request("/api/decision", body)
            self.assertEqual(code, 200)
            self.assertEqual(result["state"], state)
            self.assertEqual(self.request("/api/decision", body)[0], 409)
        self.assertEqual(len(self.request("/api/review")[1]["history"]), 2)
