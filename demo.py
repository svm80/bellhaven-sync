"""Offline practice workspace with disposable records and no API transport."""

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path

from proposal_queue import PARENT, new_account


class PracticeCRM:
    def __init__(self, sites, records):
        self.sites = {s["source_url"]: s for s in sites}
        self.rows = {a["account_id"]: a for a in records}

    def source(self, site):
        return self.sites[site["source_url"]]

    def directory(self):
        return set(self.sites)

    def accounts(self):
        return deepcopy(list(self.rows.values()))

    def request(self, method, account_id="", data=None):
        if method == "POST":
            account_id = "DEMO" + str(len(self.rows) + 1)
            self.rows[account_id] = dict(
                data,
                account_id=account_id,
                lifetime_revenue=0,
                outstanding_ar=0,
                parent_name=PARENT,
                duplicate_of_account="",
                chow_current_account="",
                note="",
            )
        elif method == "PATCH":
            self.rows[account_id].update(data)
            if data.get("parent_id") == "P":
                self.rows[account_id]["parent_name"] = PARENT
        elif method != "GET":
            raise ValueError("Unknown operation")
        return deepcopy(self.rows[account_id])


def fixtures():
    sites = []
    records = [dict(account_id="P", name=PARENT, status="Active", billing_state="")]
    for i, (city, state, zipcode) in enumerate(
        [
            ("Dayton", "OH", "45402"),
            ("Erie", "PA", "16501"),
            ("Toledo", "OH", "43604"),
            ("Lansing", "MI", "48911"),
            ("Fort Wayne", "IN", "46802"),
            ("Columbus", "OH", "43215"),
            ("Canton", "OH", "44702"),
        ]
    ):
        site = dict(
            name=f"Practice House of {city}",
            street=f"{i + 10} Sample Dr",
            city=city,
            state=state,
            zip=zipcode,
            phone=f"555-010-{1000 + i}",
            source_url=f"practice:{i}",
            care_offerings=["Assisted Living"],
        )
        sites.append(site)
        if i == 3:
            continue
        row = dict(
            new_account(site, "P"),
            account_id=f"A{i}",
            parent_name=PARENT,
            duplicate_of_account="",
            chow_current_account="",
            note="",
            lifetime_revenue=0,
            outstanding_ar=0,
        )
        if i == 0:
            row["name"] = "Dayton Garden Residence"
        if i == 1:
            row.update(
                parent_id="B",
                parent_name="Practice Group",
                lifetime_revenue=5000,
                outstanding_ar=320,
            )
        if i == 2:
            row.update(name="Meadow Residence", phone="555-010-1111")
        if i == 4:
            records.append(dict(row, account_id="COPY", phone="555-010-2222"))
        if i == 5:
            row.update(
                parent_id="B", parent_name="Practice Group", lifetime_revenue=2000
            )
        records.append(row)
    return sites, records


def prepare():
    tmp = tempfile.TemporaryDirectory()
    os.chdir(tmp.name)
    sites, records = fixtures()
    Path("locations.json").write_text(json.dumps(sites))
    Path("crm_snapshot.json").write_text(
        json.dumps({"data": records, "total": len(records)})
    )
    return tmp, PracticeCRM(sites, records)
