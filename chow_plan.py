"""Generate conceptual CHOW reviews only; never call the CRM."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

REASON = "SOP: preserve old parent; review new current account and CHOW link"

def make_plans(queue):
    plans = []
    for case in queue["unresolved"]:
        if case.get("reason") != REASON:
            continue
        site = case["site"]
        matches = case["candidates"]
        if len(matches) != 1 or matches[0]["score"] < 95:
            raise ValueError("CHOW candidate is not unique and strong")
        old = matches[0]["account"]
        if old.get("chow_current_account") or old.get("duplicate_of_account"):
            raise ValueError("Existing link needs manual investigation")
        if not (old.get("lifetime_revenue", 0) > 0 and old.get("outstanding_ar", 0) > 0):
            raise ValueError("Financial criteria changed")
        preview = {"name": site["name"], "parent_id": queue["parent_id"],
                   "billing_street": site["street"], "billing_city": site["city"],
                   "billing_state": site["state"], "billing_zip": site["zip"],
                   'care_type': None,  # mapping not verified
                   "status": "Active"}
        plan = {"kind": "chow_review_only", "site": site, "match": matches[0],
                "old_before": old, "new_account_preview": preview,
                "old_link_after": {"chow_current_account": "<verified new account ID>"},
                'note': 'Concept only: not an API payload or approval. Preserve old parent. Care mapping is unresolved.'}
        raw = json.dumps(plan, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        plan["id"] = hashlib.sha256(raw.encode()).hexdigest()
        plans.append(plan)
    return plans

def main():
    with open("proposals.json", encoding="utf-8") as f:
        plans = make_plans(json.load(f))
    fd, filename = tempfile.mkstemp(prefix=".chow-", dir=".")
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(plans, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, "chow_plans.json")
    finally:
        tmp.unlink(missing_ok=True)
    print(f"{len(plans)} conceptual CHOW plans; no CRM writes")

if __name__ == "__main__":
    main()
