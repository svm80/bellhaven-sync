"""Shared review state for staged refreshes, the reviewer and guarded apply."""
import json
from pathlib import Path


def history(root):
    def load(name):
        path = Path(root) / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return load("decisions.json"), load("apply_log.json")


def unresolved_attempt(account_id, journal):
    if not isinstance(journal, dict):
        raise ValueError("Invalid journal")
    for entry in journal.values():
        if not isinstance(entry, dict):
            raise ValueError("Invalid journal entry")
        if entry.get("state") != "applied" and entry.get("account_id") in (None, "", account_id):
            return True
    return False


def partition(queue, decisions, journal):
    """Keep exact reviewed evidence available for apply without re-offering it."""
    if not isinstance(decisions, dict) or not isinstance(journal, dict):
        raise ValueError("Invalid review history")
    pending, retained, seen = [], [], set()
    for p in queue["proposals"] + queue.get("retained", []):
        pid = p["id"]
        if pid in seen:
            raise ValueError("Duplicate proposal ID")
        seen.add(pid)
        if (pid in decisions or pid in journal or
                unresolved_attempt(p["before"]["account_id"], journal) or
                p in queue.get("retained", [])):
            retained.append(p)
        else:
            pending.append(p)
    return dict(queue, proposals=pending, retained=retained)


def status(p, decisions, journal):
    pid = p["id"]
    if pid in journal:
        return "Apply journal (local): " + str(journal[pid].get("state", "unknown"))
    if unresolved_attempt(p["before"]["account_id"], journal):
        return "Reconcile outstanding attempt before any action"
    decision = decisions.get(pid, {})
    if decision.get("status") == "rejected":
        return "rejected"
    if decision.get("status") == "approved" and decision.get("proposal") == p:
        return "approved for later apply"
    return "Evidence or decision changed · reconcile manually"
