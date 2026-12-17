"""Offline evidence inventory. No network, decisions, or executable payloads."""
from collections import Counter
import json
from pathlib import Path

from candidate_report import direction_norm, build_rows
from chow_plan import REASON
from manual_review import case_id, load
from proposal_queue import generate
from publication_guard import read_guard
from review_state import history, partition, status

# Observed vocabulary only. These hypotheses must never populate CRM fields.
HYPOTHESES = {"Memory Support": "Memory Care",
              "Short-Term Rehabilitation & Nursing": "Skilled Nursing"}


def care(site, accounts):
    offerings = site.get("care_offerings")
    if not isinstance(offerings, list) or not offerings or any(
            not isinstance(o, str) or not o.strip() for o in offerings):
        return "Verify source offerings"
    if len(offerings) > 1:
        return "Multiple offerings · verify representation without dropping services"
    label = offerings[0]
    if label in HYPOTHESES:
        return "Confirm possible mapping to " + HYPOTHESES[label]
    if not accounts:
        return "No CRM comparison"
    if all(a.get("care_type") == label for a in accounts):
        return "Same label"
    return "Verify differing labels"


def classify(site, accounts, reasons, changes, parent):
    if not accounts:
        return "No ranked candidate · search alternate identities"
    if len(accounts) > 1:
        same = [a for a in accounts if a["name"] == site["name"]
                and a.get("parent_id") == parent and site.get("street")
                and direction_norm(a.get("billing_street")) == direction_norm(site["street"])]
        return "Possible duplicate · verify survivor" if len(same) > 1 else "Multiple candidates"
    if REASON in reasons:
        return "CHOW review · preserve historical parent"
    if changes:
        return "Field differences · see decision state"
    if reasons:
        if all(r.startswith("Verify care mapping") for r in reasons):
            return "Care review"
        return "Manual investigation"
    return "Aligned on queue checks"


def inventory(rows, queue, decisions, journal, reviews):
    queue = partition(queue, decisions, journal)
    records = []
    def flag(case):
        entries = reviews.get(case_id(case), [])
        return {"reason": case["reason"], "local_review": entries[-1]["outcome"] if entries else None}
    for row in rows:
        site = row["site"]
        accounts = [m["account"] for m in row["candidates"]]
        flags = [flag(x) for x in queue["unresolved"] if x.get("site") == site]
        changes = []
        for p in queue["proposals"] + queue["retained"]:
            if p["site"] == site:
                changes.append({"proposal_id": p["id"], "account": p["before"]["account_id"],
                                "state": "pending" if p in queue["proposals"] else status(p, decisions, journal),
                                "diff": {k: [p["before"].get(k), v] for k, v in p["changes"].items()}})
        evidence = []
        for m in row["candidates"]:
            a = m["account"]
            evidence.append(dict(score=m["score"], basis=m["reason"], **{
                k: a.get(k) for k in ("account_id", "name", "parent_id", "parent_name", "status",
                                      "billing_street", "billing_city", "billing_state", "billing_zip",
                                      "care_type", "lifetime_revenue", "outstanding_ar",
                                      "duplicate_of_account", "chow_current_account")}))
        records.append(dict(site=site, category=classify(site, accounts, [f["reason"] for f in flags],
                                                      changes, queue["parent_id"]),
                            care_check=care(site, accounts), candidates=evidence, flags=flags,
                            field_reviews=changes))
    unmatched = [dict(flag(x), account_id=x["account"]["account_id"], name=x["account"]["name"],
                      status=x["account"]["status"], guidance="Verify operator independently. Do not infer closure.")
                 for x in queue["unresolved"] if "account" in x]
    return dict(scope="Saved evidence only. No authorization or API payloads.",
                parent_id=queue["parent_id"], pending=len(queue["proposals"]),
                categories=Counter(x["category"] for x in records),
                care_summary=Counter(x["care_check"] for x in records),
                locations=records, unmatched_children=unmatched)


def snapshot():
    def read(name):
        return json.loads(Path(name + ".json").read_text(encoding="utf-8"))
    with read_guard():
        sites, crm, rows = read("locations"), read("crm_snapshot"), read("candidates")
        accounts = crm["data"]
        if build_rows(sites, crm) != rows:
            raise ValueError("Candidate evidence differs from snapshot")
        queue = generate(rows, accounts)
        saved = read("proposals")
        if (saved["parent_id"] != queue["parent_id"] or saved["unresolved"] != queue["unresolved"]
                or sorted(saved["proposals"] + saved.get("retained", []), key=lambda p: p["id"])
                != sorted(queue["proposals"], key=lambda p: p["id"])):
            raise ValueError("Saved queue differs from current evidence")
        return inventory(rows, saved, *history("."), load())


if __name__ == "__main__":
    print(json.dumps(snapshot(), ensure_ascii=False, indent=2, allow_nan=False))
