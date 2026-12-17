from publication_guard import guarded
import fcntl
import getpass
import json
from review_state import unresolved_attempt
import math
import os
import sys
from datetime import datetime, timezone
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://analyst-assessment-production.up.railway.app/api/v1/accounts"
ALLOWED = {"name", "parent_id"}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class CRM:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, account_id, method, changes=None):
        if method == "PATCH":
            if not isinstance(changes, dict) or not changes or not set(changes) <= ALLOWED:
                raise ValueError("Unsupported account update")
        elif method != "GET" or changes is not None:
            raise ValueError("Unsupported account operation")
        url = BASE + "/" + quote(account_id, safe="")
        body = None if changes is None else json.dumps(changes).encode("utf-8")
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = Request(url, data=body, headers=headers, method=method)
        with self.opener.open(req, timeout=20) as response:
            if response.status != 200:
                raise ValueError("Unexpected account response status")
            data = response.read(1048577)
            if len(data) > 1048576:
                raise ValueError("Response too large")
        if method == "GET":
            result = json.loads(data)
            if not isinstance(result, dict) or result.get("account_id") != account_id:
                raise ValueError("Unexpected account response")
            return result

    def get(self, account_id):
        return self.request(account_id, "GET")

    def patch(self, account_id, changes):
        self.request(account_id, "PATCH", changes)

def read_json(path, default=None):
    if not os.path.exists(path) and default is not None:
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def save_journal(data):
    tmp = "apply_log.json.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, "apply_log.json")
    directory = os.open(".", os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)

@guarded
def approved_proposal(pid):
    decisions = read_json("decisions.json")
    decision = decisions.get(pid)
    queue = read_json("proposals.json")
    matches = [p for p in queue["proposals"] + queue.get("retained", []) if p.get("id") == pid]
    if not decision or decision.get("status") != "approved" or len(matches) != 1:
        raise ValueError("Not uniquely approved")
    p = matches[0]
    if decision.get("proposal") != p or p.get("kind") != "patch":
        raise ValueError("Reviewed proposal differs from current queue")
    before, changes = p["before"], p["changes"]
    if not isinstance(before, dict) or not isinstance(changes, dict) or not changes or not set(changes) <= ALLOWED:
        raise ValueError("Invalid changes")
    if not isinstance(before.get("account_id"), str) or not before["account_id"].isalnum():
        raise ValueError("Invalid account id")
    if any(not isinstance(v, str) or not v or before.get(k) == v for k, v in changes.items()):
        raise ValueError("Invalid change value")
    if before.get("status") != "Active" or before.get("duplicate_of_account") or before.get("chow_current_account"):
        raise ValueError("Account requires manual review")
    site_zip = p.get("site", {}).get("zip")
    billing_zip = before.get("billing_zip")
    if site_zip and billing_zip and site_zip.strip() != billing_zip.strip():
        raise ValueError("Resolve ZIP conflict before applying")
    if "parent_id" in changes:
        revenue, ar = before.get("lifetime_revenue"), before.get("outstanding_ar")
        if type(revenue) not in (int, float) or type(ar) not in (int, float) or not math.isfinite(revenue) or not math.isfinite(ar) or revenue < 0 or ar < 0:
            raise ValueError("Financial fields require review")
        if revenue > 0 and ar > 0:
            raise ValueError("SOP requires preserving the old parent")
    return p

@guarded
def apply_one(pid, client):
    lockfd = os.open("apply.lock", os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(lockfd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        p = approved_proposal(pid)
        log = read_json("apply_log.json", {})
        if pid in log or unresolved_attempt(p["before"]["account_id"], log):
            raise ValueError("Already attempted: reconcile rather than retry")
        before, changes = p["before"], p["changes"]
        account_id = before["account_id"]
        live = client.get(account_id)
        if not isinstance(live, dict) or any(k not in live or live[k] != v for k, v in before.items()):
            raise ValueError("Live account differs from reviewed before state")
        if "parent_id" in changes:
            parent = client.get(changes["parent_id"])
            if (not isinstance(parent, dict) or parent.get("account_id") != changes["parent_id"]
                    or parent.get("name") != "Bellhaven Senior Living (Parent Account)"
                    or parent.get("status") != "Active"):
                raise ValueError("Target parent is not the active Bellhaven parent")
        now = datetime.now(timezone.utc).isoformat()
        log[pid] = {"state": "inflight", "account_id": account_id, "at": now}
        save_journal(log)
        try:
            client.patch(account_id, changes)
            after = client.get(account_id)
            if not isinstance(after, dict) or after.get("account_id") != account_id or any(after.get(k) != v for k, v in changes.items()):
                raise ValueError("Read-back did not verify the changes")
            log[pid]["state"] = "applied"
            log[pid]["verified_at"] = datetime.now(timezone.utc).isoformat()
            save_journal(log)
        except Exception:
            log[pid]["state"] = "uncertain"
            save_journal(log)
            raise RuntimeError("Outcome uncertain; inspect CRM and reconcile manually. Do not retry.")

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 apply_approved.py PROPOSAL_ID")
    pid = sys.argv[1]
    try:
        approved_proposal(pid)
        token = getpass.getpass("CRM token (hidden): ").strip()
        if not token:
            raise ValueError("No token")
        apply_one(pid, CRM(token))
        print("Applied and verified:", pid)
    except Exception as exc:
        print("Stopped:", str(exc) if isinstance(exc, (ValueError, RuntimeError)) else "Preflight failed; no automatic retry.")
        sys.exit(1)
