"""Guarded write path. Browser input selects an evidence ID, never a payload."""

import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, build_opener

import crm_snapshot
import scraper
from proposal_queue import build, finance
from publication_guard import read_guard


class CRM:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(crm_snapshot.NoRedirect())

    def directory(self):
        return set(scraper.discover())

    def accounts(self):
        return crm_snapshot.fetch_all(self.token)

    def source(self, site):
        if not site["source_url"].startswith(scraper.BASE + "/communities/"):
            raise ValueError("Invalid directory link")
        return scraper.read_location(site["source_url"])

    def request(self, method, account_id="", data=None):
        if (method, bool(account_id)) not in {
            ("GET", True),
            ("POST", False),
            ("PATCH", True),
        }:
            raise ValueError("Invalid CRM operation")
        if account_id and not account_id.isalnum():
            raise ValueError("Invalid account ID")
        url = crm_snapshot.BASE + (
            "/" + quote(account_id, safe="") if account_id else ""
        )
        req = Request(
            url,
            method=method,
            data=json.dumps(data).encode() if data else None,
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        with self.opener.open(req, timeout=25) as response:
            if response.status != (201 if method == "POST" else 200):
                raise ValueError("Unexpected CRM response")
            if method != "PATCH":
                item = json.load(response)
                if not item.get("account_id") or (
                    account_id and item["account_id"] != account_id
                ):
                    raise ValueError("Unexpected CRM identity")
                return item


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load(name, default=None):
    p = Path(name + ".json")
    if default is not None and not p.exists():
        return default
    return json.loads(p.read_text())


def save(log):
    with open("review_log.json.tmp", "w") as out:
        json.dump(log, out, indent=2)
        out.flush()

        os.fsync(out.fileno())
    os.replace("review_log.json.tmp", "review_log.json")
    directory = os.open(".", os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def blocked(item, log):
    ids = {a["account_id"] for a in item["candidates"]}
    for event in log.values():
        if event["state"] in ("Applied", "Rejected"):
            continue
        old = event["item"]
        if (
            item["site"]
            and old["site"]
            and item["site"]["source_url"] == old["site"]["source_url"]
            or any(a["account_id"] in ids for a in old["candidates"])
        ):
            return True
    return False


def inventory():
    sites, snapshot = load("locations"), load("crm_snapshot")
    items = build(sites, snapshot)
    log = load("review_log", {})
    legacy = load("decisions", {})
    attempts = load("apply_log", {})
    if legacy or attempts:
        raise ValueError(
            "Previous review files found. Reconcile prior decisions before using this version."
        )
    for item in items:
        event = log.get(item["id"])
        if event:
            item["state"] = event["state"]
        elif blocked(item, log):
            item["state"] = "Reconcile"
        elif item["changes"] or item["create"]:
            item["state"] = "Pending"
        else:
            item["state"] = item["kind"]
    return {
        "items": items,
        "history": list(reversed(log.values())),
        "accounts": snapshot["total"],
        "sites": len(sites),
        "asOf": Path("crm_snapshot.json").stat().st_mtime,
    }


def verify(actual, fields):
    if any(actual.get(k) != v for k, v in fields.items()):
        raise ValueError("Read-back mismatch")


def decide(pid, action, client=None, comment=""):
    if action not in ("approve", "reject"):
        raise ValueError("Choose approve or reject.")
    with read_guard(), open("apply.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items = [
            p
            for p in inventory()["items"]
            if p["id"] == pid and p["state"] == "Pending"
        ]
        if len(items) != 1:
            raise ValueError("Already reviewed or stale. Reload the queue.")
        p = items[0]
        log = load("review_log", {})
        entry = {
            "item": p,
            "at": now(),
            "comment": comment.strip()[:400],
            "state": "Rejected",
        }
        log[pid] = entry
        if action == "reject":
            save(log)
            return entry
        if not client:
            raise ValueError("Connect your sandbox first.")
        before = p["target"]
        patch = p["changes"].copy()
        if "parent_id" in patch and finance(before) is not False:
            raise ValueError("Cannot move a protected or unverified account.")
        if p["site"]:
            if client.source(p["site"]) != p["site"]:
                raise ValueError("The listing changed. Refresh before deciding.")
        elif client.directory() != {s["source_url"] for s in load("locations")}:
            raise ValueError("Directory changed. Refresh before deciding.")
        live = client.accounts()
        fresh = build(load("locations"), {"data": live, "total": len(live)})
        if not any(i["id"] == pid for i in fresh):
            raise ValueError("The evidence changed. Refresh before deciding.")
        if before:
            verify(client.request("GET", before["account_id"]), before)
        entry["state"] = "In progress"
        save(log)
        try:
            if p["create"]:
                new_id = client.request("POST", data=p["create"])["account_id"]
                entry["created_id"] = new_id
                save(log)
                if any(a["account_id"] == new_id for a in live):
                    raise ValueError("Existing ID returned for new account")
                created = client.request("GET", new_id)
                verify(created, p["create"])
                entry["created"] = created
                if before:
                    verify(client.request("GET", before["account_id"]), before)
                    patch = {"chow_current_account": new_id}
            if patch:
                aid = before["account_id"]
                client.request("PATCH", aid, patch)
                after = client.request("GET", aid)
                verify(after, patch)
                if p["create"]:
                    verify(
                        after,
                        {
                            k: before[k]
                            for k in (
                                "parent_id",
                                "lifetime_revenue",
                                "outstanding_ar",
                                "name",
                                "status",
                            )
                        },
                    )
                entry["after"] = after
            entry.update(state="Applied", verified_at=now())
            save(log)
            return entry
        except Exception as err:
            entry["state"] = "Reconcile"
            save(log)
            raise RuntimeError(
                "Write unverified. Inspect History and the CRM before taking further action. No automatic retry."
            ) from err
