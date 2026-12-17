import manual_review
import review_state
import review_manifest
from publication_guard import guarded, read_guard
from chow_plan import make_plans
import html
import json
import os
import secrets
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

HOST = "127.0.0.1:8765"
NONCE = secrets.token_urlsafe(32)

def esc(value):
    return html.escape(str(value), quote=True)

@guarded
def load_queue():
    with open("proposals.json", encoding="utf-8") as f:
        return json.load(f)

def load_decisions():
    if not os.path.exists("decisions.json"):
        return {}
    with open("decisions.json", encoding="utf-8") as f:
        return json.load(f)

def load_apply_log():
    if not os.path.exists("apply_log.json"):
        return {}
    with open("apply_log.json", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or any(not isinstance(v, dict) for v in data.values()):
        raise ValueError("Invalid apply journal")
    return data

def save_decisions(data):
    with open("decisions.json.tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.chmod("decisions.json.tmp", 0o600)
    os.replace("decisions.json.tmp", "decisions.json")

def page(queue, decisions):
    apply_log = load_apply_log()
    plans = make_plans(queue)
    queue = review_state.partition(queue, decisions, apply_log)
    cards = []
    if queue["retained"]:
        items = "".join("<li>" + esc(p["site"]["name"]) + " · " + esc(p["id"]) +
                        " · " + esc(review_state.status(p, decisions, apply_log)) + "</li>"
                        for p in queue["retained"])
        cards.append("<details><summary>Previously reviewed or blocked (" +
                     str(len(queue["retained"])) + ")</summary><ul>" + items + "</ul></details>")
    for p in queue["proposals"]:
        site, before = p["site"], p["before"]
        diffs = "".join(f'<li>{esc(k)}: {esc(before.get(k))} to <b>{esc(v)}</b></li>' for k, v in p["changes"].items())
        evidence = json.dumps({"website": site, "match": p["match"], "crm_before": before}, indent=2, ensure_ascii=False)
        form = f'<form method="post" action="/decide"><input type="hidden" name="nonce" value="{esc(NONCE)}"><input type="hidden" name="id" value="{esc(p["id"])}"><button name="decision" value="approved">Approve for later apply</button> <button name="decision" value="rejected">Reject</button></form>'
        cards.append(f'<article><h2>{esc(site.get("name"))}</h2><p>Proposal <code>{esc(p["id"])}</code> | Account {esc(before.get("account_id"))} |  {esc(p["match"]["reason"])}  | Status: pending</p><ul>{diffs}</ul><details><summary>Supporting evidence and full before state</summary><pre>{esc(evidence)}</pre></details>{form}</article>')
    reviews = manual_review.load()
    manuals = ''.join(manual_review.render(x, reviews, NONCE) for x in queue['unresolved'])
    manuals = manual_review.history(reviews) + manuals
    manuals = '<h2>Conceptual CHOW plans (read-only; not approval or API payload)</h2>' + ''.join('<article><h3>' + esc(p['site']['name']) + '</h3><p>Preserve old parent. Verify identity, finances and new-account fields before any action.</p><details><summary>Plan and evidence</summary><pre>' + esc(json.dumps(p, indent=2, ensure_ascii=False)) + '</pre></details></article>' for p in plans) + manuals
    if os.path.exists("manual_findings.txt"):
        with open("manual_findings.txt", encoding="utf-8") as f:
            findings = f.read()
        manuals = '<details><summary>Local investigation notes (may be stale; not decisions)</summary><pre>' + esc(findings) + '</pre></details>' + manuals
    manuals = '<p>Counts are flags, not unique accounts.</p><ul>' + ''.join(f'<li>{esc(r)}: {sum(x["reason"] == r for x in queue["unresolved"])}</li>' for r in sorted({x["reason"] for x in queue["unresolved"]})) + '</ul>' + manuals
    cards.append('<h2>Local apply journal (not a live CRM query)</h2><details><summary>View ' + str(len(apply_log)) + ' journal entries and reviewed evidence</summary><pre>' + esc(json.dumps({"journal": apply_log, "reviewed_decisions": {pid: decisions.get(pid) for pid in apply_log}}, indent=2, ensure_ascii=False)) + '</pre></details>')
    cards.insert(0, f'<p>Current local queue: {len(queue["proposals"])} field-update proposals; {len(queue["unresolved"])} manual investigations. An empty proposal queue does not mean the CRM is fully corrected.</p>')    
    return ('<!doctype html><html><head><meta charset="utf-8"><title>Bellhaven decision queue</title><style>body{font:16px sans-serif;max-width:900px;margin:2em auto;padding:0 1em;background:#f3f6f8;color:#172333}article{background:white;padding:1em;margin:1em 0;border:1px solid #ccd7e0;border-radius:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere}button{padding:.6em;margin:.4em 0}h2{font-size:1.2em}</style></head><body><h1>Bellhaven decision queue</h1><p>Approvals are staged locally. This review app does not write to the CRM. Verify identity and evidence before deciding; refresh the snapshot before any later apply.</p><p><a href="/inventory">All locations, care checks and unmatched accounts</a></p><h2>Pending field updates</h2>' + "".join(cards) + '<h2>Manual investigations (no automatic action)</h2>' + manuals + '</body></html>')

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, code, body):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") == HOST and self.path == "/inventory":
            try:
                data = review_manifest.snapshot()
                cards = []
                for item in data["locations"]:
                    evidence = esc(json.dumps(item, indent=2, ensure_ascii=False))
                    cards.append(f'<details><summary>{esc(item["site"]["name"])} · '
                                 f'{esc(item["category"])} · {esc(item["care_check"])}</summary>'
                                 f'<pre>{evidence}</pre></details>')
                unmatched = esc(json.dumps(data["unmatched_children"], indent=2, ensure_ascii=False))
                body = ('<!doctype html><meta charset="utf-8"><title>Location evidence</title>'
                        '<style>body{font:16px/1.6 system-ui;max-width:75em;margin:2em auto}'
                        'details{padding:.6em;border-bottom:1px solid #ccc}summary{cursor:pointer}'
                        'pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
                        '<a href="/">Back to review</a><h1>Location evidence</h1>'
                        '<p>Saved snapshot only. Care mappings are hypotheses. No actions on this page.</p>'
                        + ''.join(cards) + '<h2>Unmatched Bellhaven accounts</h2><pre>' + unmatched + '</pre>')
                return self.respond(200, body)
            except (OSError, ValueError, KeyError, TypeError):
                return self.respond(500, "Cannot verify inventory against saved inputs.")
        if self.headers.get("Host") != HOST or self.path != "/":
            return self.respond(404, "Not found")
        try:
            self.respond(200, page(load_queue(), load_decisions()))
        except (OSError, ValueError, KeyError):
            self.respond(500, "Could not load queue or decisions. If refresh is ongoing, wait; if interrupted, run a successful refresh. See README.")

    def do_manual(self):
        if self.headers.get("Host") != HOST or self.headers.get("Origin") != "http://" + HOST:
            return self.respond(403, "Forbidden")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 4096 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValueError("Bad form")
            form = parse_qs(self.rfile.read(length).decode("utf-8"), strict_parsing=True)
            if set(form) != {"nonce", "id", "outcome", "source", "evidence"} or any(len(v) != 1 for v in form.values()) or form["nonce"][0] != NONCE:
                raise ValueError("Bad form")
            manual_review.record(load_queue(), form["id"][0], form["outcome"][0], form["source"][0], form["evidence"][0])
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (OSError, ValueError, KeyError, UnicodeError):
            self.respond(400, "Manual review not saved. Check evidence and refresh state.")

    def do_POST(self):
        if self.path == "/manual":
            return self.do_manual()
        if self.headers.get("Host") != HOST or self.headers.get("Origin") != "http://" + HOST or self.path != "/decide":
            return self.respond(403, "Forbidden")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 4096 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValueError("Bad form")
            form = parse_qs(self.rfile.read(length).decode("utf-8"), strict_parsing=True)
            if set(form) != {"nonce", "id", "decision"} or any(len(v) != 1 for v in form.values()) or form["nonce"][0] != NONCE:
                raise ValueError("Bad form")
            pid, decision = form["id"][0], form["decision"][0]
            with read_guard():
                decisions = load_decisions()
                queue = review_state.partition(load_queue(), decisions, load_apply_log())
                proposals = {p["id"]: p for p in queue["proposals"]}
                if pid not in proposals or pid in decisions or pid in load_apply_log() or decision not in ("approved", "rejected"):
                    raise ValueError("Invalid or already decided")
                decisions[pid] = {"status": decision, "at": datetime.now(timezone.utc).isoformat(), "proposal": proposals[pid]}
                save_decisions(decisions)
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (OSError, ValueError, KeyError, UnicodeError):
            self.respond(400, "Decision not saved. If refresh is ongoing, wait; if interrupted, run a successful refresh. See README.")

if __name__ == "__main__":
    print("Local review only: http://" + HOST + "/  (Ctrl-C to stop)")
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
