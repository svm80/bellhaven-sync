"""Serve only the exported UI and a restricted review API on loopback."""

import argparse
import json
import mimetypes
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from apply_approved import CRM, decide, inventory
from publication_guard import read_guard

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "web" / "out"

NONCE = secrets.token_urlsafe(32)


def load_queue():
    with read_guard():
        return inventory()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, code, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob: https://*.mapbox.com; connect-src 'self' https://*.mapbox.com https://*.mapbox.cn; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.respond(403, {})
        path = urlsplit(self.path).path
        if path == "/api/review":
            try:
                return self.respond(
                    200,
                    dict(
                        load_queue(),
                        nonce=NONCE,
                        demo=self.server.demo,
                        connected=bool(self.server.client),
                        mapToken=self.server.map_token,
                    ),
                )
            except (OSError, ValueError, KeyError):
                return self.respond(
                    409,
                    {
                        "error": "No consistent snapshot. Run daily.py, then reload. Keep previous review files separate."
                    },
                )
        file = (STATIC / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if file.is_relative_to(STATIC) and file.is_file():
            return self.respond(
                200,
                file.read_bytes(),
                mimetypes.guess_type(file)[0] or "application/octet-stream",
            )
        self.respond(404, {})

    def do_POST(self):
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("X-Review") != NONCE
            or self.headers.get_content_type() != "application/json"
            or self.path not in ("/api/decision", "/api/connect")
        ):
            return self.respond(403, {})
        try:
            size = int(self.headers["Content-Length"] or 0)
            if not 0 < size < 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/connect":
                if (
                    self.server.demo
                    or set(data) != {"token"}
                    or not data["token"].strip()
                ):
                    return self.respond(400, {"error": "Invalid connection request"})
                client = CRM(data["token"].strip())
                ids = {row["account_id"] for row in client.accounts()}
                with read_guard():
                    saved = json.loads(Path("crm_snapshot.json").read_text())["data"]
                    if not {a["account_id"] for a in saved} <= ids:
                        return self.respond(
                            409,
                            {"error": "Account IDs differ. Refresh your workspace."},
                        )
                self.server.client = client
                return self.respond(200, {"connected": True})
            if set(data) != {"id", "action", "comment", "token"} or not all(
                isinstance(v, str) for v in data.values()
            ):
                return self.respond(400, {"error": "Invalid decision"})
            client = self.server.client
            if data["action"] == "approve" and not client and data["token"].strip():
                client = CRM(data["token"].strip())
            entry = decide(data["id"], data["action"], client, data["comment"])
            if entry["state"] == "Applied":
                self.server.client = client
            self.respond(200, entry)
        except RuntimeError as exc:
            self.respond(409, {"error": str(exc)})
        except Exception:
            self.respond(
                409,
                {
                    "error": "Decision stopped. Check the token, network, evidence and History. Refresh if the records changed."
                },
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    os.chdir(ROOT)
    if not (STATIC / "index.html").exists():
        raise SystemExit("Build the interface first with npm --prefix web run build")
    port = 8766 if args.demo else 8765
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.host = f"127.0.0.1:{port}"
        server.demo = args.demo
        key = os.environ.get("NEXT_PUBLIC_MAPBOX_TOKEN", "")
        server.map_token = key if key.startswith("pk.") and not args.demo else ""
        server.client = None
        if args.demo:
            from demo import prepare

            _sandbox, server.client = prepare()
        print("http://" + server.host, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
