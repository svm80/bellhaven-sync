"""Fetch a read-only CRM snapshot after the user enters the token."""

import getpass
import json
import os
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://analyst-assessment-production.up.railway.app/api/v1/accounts"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_all(token):
    accounts = []
    total = None
    page = 1
    opener = build_opener(NoRedirect())
    while True:
        url = f"{BASE}?page={page}&page_size=50"
        req = Request(url, headers={"Authorization": f"Bearer {token}"})
        with opener.open(req, timeout=20) as response:
            if response.status != 200:
                raise ValueError("Unexpected account list status")
            result = json.load(response)
        batch = result["data"]
        if result["page"] != page or not isinstance(batch, list):
            raise ValueError("Unexpected page")
        if total is None:
            total = result["total"]
            if not isinstance(total, int) or total < 0:
                raise ValueError("Invalid total")
        if result["total"] != total:
            raise ValueError("Total changed during fetch")
        accounts.extend(batch)
        if len(accounts) >= total:
            break
        if not batch or page >= 1000:
            raise ValueError("Incomplete snapshot")
        page += 1
    ids = [row["account_id"] for row in accounts]
    if len(accounts) != total or not all(ids) or len(set(ids)) != total:
        raise ValueError("Duplicate or missing account IDs")
    return accounts


def main(token=None):
    token = (
        getpass.getpass("Exercise token (hidden, not saved): ")
        if token is None
        else token
    ).strip()
    if not token:
        print("No token; no request sent.")
        raise SystemExit(1)
    try:
        accounts = fetch_all(token)
    except Exception as error:
        print("Could not fetch a complete snapshot:", type(error).__name__)
        print("No snapshot replaced and no CRM changes made.")
        raise SystemExit(1)
    finally:
        token = None
    total = len(accounts)
    temp = "crm_snapshot.json.tmp"
    with open(temp, "w", encoding="utf-8") as output:
        json.dump({"data": accounts, "total": total}, output, indent=2)
        output.write("\n")
    os.replace(temp, "crm_snapshot.json")
    print(f"Saved {total} accounts to crm_snapshot.json; no CRM changes made.")


if __name__ == "__main__":
    main()
