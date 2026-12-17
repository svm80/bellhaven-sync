"""Local assertions for unlisted accounts and holds for site flags. Never writes to the CRM."""
import fcntl
import hashlib
import html
import json
import os
import tempfile
from datetime import datetime, timezone

PATH = "manual_reviews.json"
REASON = "No geography-based candidate; investigate manually"
OUTCOMES = ("hold", "current", "not_current")

def case_id(case):
    raw = json.dumps(case, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def unlisted(case):
    account = case.get("account")
    return case.get("reason") == REASON and isinstance(account, dict) and isinstance(account.get("account_id"), str) and bool(account["account_id"].strip()) and "site" not in case

def eligible(case):
    site = case.get("site")
    reason = case.get("reason")
    return unlisted(case) or (isinstance(site, dict) and isinstance(site.get("name"), str)
                              and bool(site["name"].strip()) and isinstance(reason, str) and bool(reason.strip()) and reason != REASON)

def outcomes_for(case):
    return OUTCOMES if unlisted(case) else ("hold",)


def load():
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or any(not isinstance(v, list) or not v or any(not isinstance(r, dict) for r in v) for v in data.values()):
        raise ValueError("Invalid manual review ledger")
    return data

def record(queue, cid, outcome, source, evidence):
    cases = [c for c in queue["unresolved"] if eligible(c) and case_id(c) == cid]
    source, evidence = source.strip(), evidence.strip()
    if len(cases) != 1 or outcome not in outcomes_for(cases[0]):
        raise ValueError("Invalid case or classification")
    if not 3 <= len(source) <= 512 or not 10 <= len(evidence) <= 2000:
        raise ValueError("Source and substantive evidence required")
    lockfd = os.open(".manual_reviews.lock", os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(lockfd, "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load()
        data.setdefault(cid, []).append({"outcome": outcome, "source": source, "evidence": evidence,
                                  "at": datetime.now(timezone.utc).isoformat(), "case": cases[0]})
        fd, tmp = tempfile.mkstemp(prefix=".manual_reviews-", dir=".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, PATH)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

def esc(value):
    return html.escape(str(value), quote=True)

def render(case, reviews, nonce):
    name = case.get("site", case.get("account", {})).get("name")
    body = "<article><h3>" + esc(name) + "</h3><p>" + esc(case["reason"]) + "</p>"
    body += "<details><summary>Evidence</summary><pre>" + esc(json.dumps(case, indent=2, ensure_ascii=False)) + "</pre></details>"
    if eligible(case):
        cid = case_id(case)
        if cid in reviews:
            body += "<p>Latest local assertion (not CRM state):</p><pre>" + esc(json.dumps(reviews[cid][-1], indent=2, ensure_ascii=False)) + "</pre>"
        body += '<p>Record a reviewer assertion only. Absence alone is not proof of ownership or closure. No CRM action is generated. New entries retain prior history.</p>'
        body += '<form method="post" action="/manual"><input type="hidden" name="nonce" value="' + esc(nonce) + '"><input type="hidden" name="id" value="' + cid + '">'
        body += '<label>Classification <select name="outcome" required><option value="">Choose</option><option value="hold">Hold / unresolved</option>'
        if unlisted(case):
            body += '<option value="current">Reviewer: currently part of Bellhaven</option><option value="not_current">Reviewer: not currently part of Bellhaven</option>'
        body += '</select></label><br>'
        body += '<label>Evidence source <input name="source" required maxlength="512"></label><br><label>Evidence and rationale <textarea name="evidence" required maxlength="2000"></textarea></label><br><button type="submit">Record locally</button></form>'
    return body + "</article>"

def history(reviews):
    return "<details><summary>Local manual classification history (not CRM state)</summary><pre>" + esc(json.dumps(reviews, indent=2, ensure_ascii=False)) + "</pre></details>"
