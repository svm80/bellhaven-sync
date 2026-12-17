import math
import review_state
import hashlib
import json
import os
import re
GENERIC_NAME_WORDS = set("bellhaven senior living care center centre health healthcare assisted memory nursing rehab rehabilitation of the at and community communities manor home retirement house village place".split())

def name_tokens(value):
    if not isinstance(value, str):
        return set()
    return set(re.findall(r"[a-z0-9]+", value.lower())) - GENERIC_NAME_WORDS

# Full-name equivalence is review evidence, not identity proof.
def name_words(value): return [("rehabilitation" if t == "rehab" else t) for t in re.findall(r"[a-z0-9]+", value.lower().replace("&", " and "))]
def equivalent_name(a, b): return isinstance(a, str) and isinstance(b, str) and bool(name_words(a)) and name_words(a) == name_words(b)


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()

def generate(rows, accounts):
    parents = {a["parent_id"] for a in accounts if a.get("parent_name") == "Bellhaven Senior Living (Parent Account)" and a.get("parent_id")}
    if len(parents) != 1:
        raise ValueError("Expected one Bellhaven parent ID")
    parent = next(iter(parents))
    by_id = {a["account_id"]: a for a in accounts}
    if len(by_id) != len(accounts):
        raise ValueError("Duplicate CRM account IDs")
    proposals, unresolved, linked = [], [], set()
    for row in rows:
        site, matches = row["site"], row["candidates"]
        linked.update(m["account"]["account_id"] for m in matches)
        if len(matches) != 1 or matches[0]["score"] < 95 or sum(1 for r in rows for m in r["candidates"] if m["account"]["account_id"] == matches[0]["account"]["account_id"]) != 1:
            unresolved.append({"site": site, "candidates": matches, "reason": "No unique strong candidate; investigate before deciding"})
            continue
        match = matches[0]
        account = by_id.get(match["account"]["account_id"])
        if not account or account.get("status") != "Active" or account.get("duplicate_of_account") or account.get("chow_current_account"):
            unresolved.append({"site": site, "candidates": matches, "reason": "Account state needs manual investigation"})
            continue
        if not (isinstance(site.get("name"), str) and site.get("name") and site.get("name") == account.get("name")) and not ((name_tokens(site.get("name")) & name_tokens(account.get("name"))) - name_tokens(site.get("city"))) and not (account.get("parent_id") == parent and equivalent_name(site.get("name"), account.get("name"))):
            unresolved.append({"site": site, "candidates": matches, "reason": "Names lack a shared distinctive token; verify identity manually"})
            continue
        zip_conflict = (isinstance(site.get("zip"), str) and isinstance(account.get("billing_zip"), str) and site["zip"].strip() and account["billing_zip"].strip() and site["zip"].strip() != account["billing_zip"].strip())
        if zip_conflict:
            unresolved.append({"site": site, "candidates": matches, "reason": "Website ZIP differs from billing ZIP; verify address manually"})
        changes = {}
        if account.get("name") != site.get("name"):
            changes["name"] = site["name"]
        offerings = site.get("care_offerings")
        if not isinstance(offerings, list) or len(offerings) != 1 or not isinstance(offerings[0], str) or not offerings[0].strip() or account.get("care_type") != offerings[0]:
            unresolved.append({"site": site, "candidates": matches, "reason": "Verify care mapping and representation manually"})
        if account.get("parent_id") != parent:
            revenue, ar = account.get("lifetime_revenue"), account.get("outstanding_ar")
            if type(revenue) not in (int, float) or type(ar) not in (int, float) or not math.isfinite(revenue) or not math.isfinite(ar) or revenue < 0 or ar < 0:
                unresolved.append({"site": site, "candidates": matches, "reason": "Financial fields need verification before parent change"})
                continue
            if revenue > 0 and ar > 0:
                unresolved.append({"site": site, "candidates": matches, "reason": "SOP: preserve old parent; review new current account and CHOW link"})
                continue
            changes["parent_id"] = parent
        if zip_conflict or not changes:
            continue
        proposal = {"kind": "patch", "site": site, "match": match, "before": account, "changes": changes}
        proposal["id"] = fingerprint({"site": site, "reason": match["reason"], "before": {k: account.get(k) for k in ("account_id", "name", "parent_id", "billing_street", "billing_city", "billing_state", "billing_zip", "care_type", "status", "lifetime_revenue", "outstanding_ar", "chow_current_account", "duplicate_of_account")}, "changes": changes})
        proposals.append(proposal)
    for account in accounts:
        if account.get("parent_id") == parent and account["account_id"] not in linked:
            tokens = name_tokens(account.get("name"))
            hints = []
            for row in rows:
                site = row["site"]
                shared = sorted(tokens & name_tokens(site.get("name")))
                if shared:
                    hints.append({"site": site, "shared_name_tokens": shared})
            unresolved.append({"account": account, "reason": "No geography-based candidate; investigate manually", "name_only_hints": hints, "hint_limit": "Shared tokens do not prove identity; no hints do not prove absence"})
    return {"parent_id": parent, "proposals": proposals, "unresolved": unresolved}

def main(history_root="."):
    with open("candidates.json", encoding="utf-8") as f:
        rows = json.load(f)
    with open("crm_snapshot.json", encoding="utf-8") as f:
        accounts = json.load(f)["data"]
    result = review_state.partition(generate(rows, accounts), *review_state.history(history_root))
    with open("proposals.json.tmp", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    os.replace("proposals.json.tmp", "proposals.json")
    
    print(f'{len(result["proposals"])} patch proposals; {len(result["unresolved"])} manual investigations. No CRM writes.')

if __name__ == "__main__":
    main()
