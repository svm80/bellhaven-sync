"""Turn ranked candidates into one reviewable recommendation per community."""

import hashlib
import json
import math
import re
from collections import Counter

from candidate_report import build_rows, direction_norm, norm

PARENT = "Bellhaven Senior Living (Parent Account)"
CARE = {
    "Memory Support": "Memory Care",
    "Assisted Living": "Assisted Living",
    "Short-Term Rehabilitation & Nursing": "Skilled Nursing",
    "Independent Living": "Independent Living",
}
ORDER = [
    "Rename",
    "Ownership transfer",
    "Reparent",
    "Duplicate",
    "Correct ZIP",
    "Create",
    "Check ownership",
    "Investigate",
    "Matched",
]


def phone(row):
    return re.sub(r"\D", "", row.get("phone") or "")[-10:]


def finance(a):
    values = a.get("lifetime_revenue"), a.get("outstanding_ar")
    if any(
        type(v) not in (float, int) or not math.isfinite(v) or v < 0 for v in values
    ):
        return None
    return all(v > 0 for v in values)


def current(a):
    return not a.get("duplicate_of_account") and not a.get("chow_current_account")


def address(s, a):
    return (
        bool(s["street"])
        and direction_norm(s["street"]) == direction_norm(a["billing_street"])
        and norm(s["city"]) == norm(a["billing_city"])
        and s["state"] == a["billing_state"]
    )


def new_account(site, parent):
    labels = site["care_offerings"]
    if len(labels) != 1 or labels[0] not in CARE:
        return None
    return dict(
        name=site["name"],
        parent_id=parent,
        status="Active",
        phone=site.get("phone", ""),
        care_type=CARE[labels[0]],
        **{"billing_" + k: site[k] for k in ("street", "city", "state", "zip")},
    )


def recommendation(site, matches, parent, shared):
    active = [a for a in matches if current(a)]
    same = [a for a in active if address(site, a) and a["billing_zip"] == site["zip"]]
    named = [a for a in same if norm(site["name"]) == norm(a["name"])]
    public = phone(site)
    contact = [a for a in active if len(public) == 10 and public == phone(a)]
    create = new_account(site, parent)

    def result(kind, why, target=None, patch=None, new=None, caution=False):
        return dict(
            kind=kind,
            reason=why,
            target=target,
            changes=patch or {},
            create=new,
            caution=caution,
        )

    def hold(why):
        return result("Investigate", why, active[0] if len(active) == 1 else None)

    if any(a["account_id"] in shared for a in active):
        return hold(
            "A CRM record appears against several listings. Confirm which location it represents."
        )
    if len(named) == 2 and len(same) == 2 and len(contact) == 1 and contact[0] in named:
        survivor = contact[0]
        loser = next(a for a in named if a != survivor)
        if (
            all(a["parent_id"] == parent and a["status"] == "Active" for a in named)
            and loser["care_type"] == survivor["care_type"]
            and loser["lifetime_revenue"] == loser["outstanding_ar"] == 0
        ):
            return result(
                "Duplicate",
                "Both copies share the name, normalized address, care and parent. Only the survivor matches the published phone. The other copy has no billing history.",
                loser,
                dict(status="Inactive", duplicate_of_account=survivor["account_id"]),
                caution=True,
            )
    if len(named) == 1:
        a = named[0]
        if a["status"] != "Active" or (contact and a not in contact):
            return hold(
                "Account status or published phone conflicts with the name match."
            )
        if a["parent_id"] == parent:
            return result(
                "Matched",
                "Name, street, ZIP and parent agree. Other candidates are shown for comparison."
                if len(matches) > 1
                else "Name, normalized street, ZIP and parent agree.",
                a,
            )
        if len(same) != 1:
            return hold(
                "Several current records share the address. Verify a successor before moving ownership."
            )
    elif len(same) == 1 and len(active) == 1:
        a = same[0]
        if a["status"] != "Active" or a["care_type"] not in [
            CARE.get(v) for v in site["care_offerings"]
        ]:
            return hold(
                "Shared premises with different care or status. Verify the operator."
            )
        if a["parent_id"] == parent:
            confirmed = a in contact
            return result(
                "Rename",
                "Street, ZIP, parent and care agree. "
                + (
                    "The directory phone also matches."
                    if confirmed
                    else "The phone and name differ. Confirm continuity before treating this as a rebrand."
                ),
                a,
                {"name": site["name"]},
                caution=not confirmed,
            )
        if norm(site["city"]) not in norm(a["name"]) or norm(site["city"]) not in norm(
            site["name"]
        ):
            return hold("The address alone cannot identify a change of operator.")
    elif (
        len(active) == 1
        and active[0] in contact
        and norm(active[0]["name"]) == norm(site["name"])
        and active[0]["parent_id"] == parent
        and active[0]["status"] == "Active"
    ):
        a = active[0]
        if address(site, a) and a["billing_zip"] != site["zip"]:
            return result(
                "Correct ZIP",
                "The street, city, name and phone agree. The ZIP differs. Confirm that billing uses the physical site.",
                a,
                {"billing_zip": site["zip"]},
                caution=True,
            )
        if re.match(r"^p\.?\s*o\.?\s*box\b", a["billing_street"], re.I):
            return result(
                "Matched",
                "Name, phone and parent agree. Retain the PO box for billing.",
                a,
            )
        return hold("The street differs despite a matching phone. Check for a move.")
    elif not matches and create:
        return result(
            "Create",
            "No candidate by local address, local name or phone. Check the directory and care mapping before creating a facility.",
            new=create,
        )
    elif (
        len(active) == 1
        and not same
        and not contact
        and create
        and active[0]["parent_id"] != parent
        and norm(active[0]["name"]) != norm(site["name"])
        and not address(site, active[0])
        and active[0]["billing_street"].split()[:1] != site["street"].split()[:1]
    ):
        return result(
            "Create",
            "A similar local name has a different street and phone. Confirm it is a separate facility before creating another record.",
            new=create,
            caution=True,
        )
    else:
        return hold(
            "No unique identity. Compare all candidates and confirm the operator before changing ownership."
        )

    protected = finance(a)
    if protected is None:
        return hold("Verify revenue and receivables before moving this account.")
    rename = a["name"] != site["name"]
    if protected:
        if not create or rename or len(active) != 1:
            return hold(
                "Billing history requires a successor. Verify identity and care before creating it."
            )
        return result(
            "Ownership transfer",
            "The name and address agree. Revenue and open AR are both positive. Create a Bellhaven account, verify it, then link the old record. Preserve its parent and balances.",
            a,
            {"chow_current_account": "ID of verified new account"},
            create,
        )
    changes = {"parent_id": parent}
    if rename:
        changes["name"] = site["name"]
    return result(
        "Reparent",
        "At least one billing measure is zero, so a direct move is eligible. "
        + (
            "Name and operator differ. Verify the acquisition before approving."
            if rename
            else "Name and address match."
        ),
        a,
        changes,
        caution=rename,
    )


def with_id(item):
    # Ignore transport timestamps. A new candidate, changed balance or different plan requires review.
    evidence = json.dumps(item, sort_keys=True, allow_nan=False, default=str)
    stable = json.loads(
        evidence,
        object_hook=lambda x: {k: v for k, v in x.items() if k != "updated_at"},
    )
    return dict(
        item, id=hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
    )


def generate(rows, accounts):
    parents = [
        a["account_id"]
        for a in accounts
        if a["name"] == PARENT and a["status"] == "Active"
    ]
    if len(parents) != 1:
        raise ValueError("Expected one active Bellhaven parent")
    parent = parents[0]
    groups = []
    for row in rows:
        s = row["site"]
        candidates = [m["account"] for m in row["candidates"]]
        for a in accounts:
            if (
                a not in candidates
                and a["account_id"] != parent
                and (
                    (len(phone(s)) == 10 and phone(s) == phone(a))
                    or (
                        norm(a["name"]) == norm(s["name"])
                        and a["billing_state"] == s["state"]
                    )
                )
            ):
                candidates.append(a)
        groups.append((s, sorted(candidates, key=lambda a: a["account_id"])))
    counts = Counter(a["account_id"] for _, group in groups for a in group)
    shared = {k for k, n in counts.items() if n > 1}
    items = []
    for site, group in groups:
        plan = recommendation(site, group, parent, shared)
        items.append(with_id(dict(site=site, candidates=group, parent=parent, **plan)))
    for a in accounts:
        if (
            a.get("parent_id") != parent
            or a["account_id"] in counts
            or not current(a)
            or a["status"] == "Inactive"
        ):
            continue
        note = (
            "Absent from Bellhaven directory. Verify current ownership before outreach."
        )
        patch = (
            {
                "status": "Needs Review",
                "note": ((a.get("note") or "") + " " + note).strip(),
            }
            if a["status"] == "Active"
            else {}
        )
        items.append(
            with_id(
                dict(
                    site=None,
                    candidates=[a],
                    parent=parent,
                    target=a,
                    create=None,
                    changes=patch,
                    kind="Check ownership" if patch else "Investigate",
                    caution=True,
                    reason="No matching listing. Keep the parent and billing history. Absence alone does not prove a sale or closure.",
                )
            )
        )
    return sorted(
        items,
        key=lambda i: (
            ORDER.index(i["kind"]),
            i["caution"],
            (i["site"] or i["target"])["name"],
        ),
    )


def build(sites, snapshot):
    return generate(build_rows(sites, snapshot), snapshot["data"])
