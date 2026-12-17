import json
import re
from difflib import SequenceMatcher

ABBR = {"street": "st", "road": "rd", "drive": "dr", "avenue": "ave",
        "boulevard": "blvd", "lane": "ln", "court": "ct", "place": "pl"}

def norm(value):
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    return " ".join(ABBR.get(word, word) for word in words)

DIRECTIONS = {"north": "n", "south": "s", "east": "e", "west": "w", "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw"}

def direction_norm(value):
    words = norm(value).split()
    return " ".join(DIRECTIONS.get(w, w) if i in (1, len(words) - 1) and words[0].isdigit() else w for i, w in enumerate(words))


def name_key(value):
    omit = {"bellhaven", "at", "the", "senior", "living", "community", "care", "center"}
    return " ".join(w for w in norm(value).split() if w not in omit)

def similarity(a, b):
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0

def rank(site, account):
    street = norm(site.get("street"))
    other = norm(account.get("billing_street"))
    zip1 = str(site.get("zip") or "")[:5]
    zip2 = str(account.get("billing_zip") or "")[:5]
    same_zip = bool(zip1 and zip1 == zip2)
    same_city = bool(site.get("city") and norm(site["city"]) == norm(account.get("billing_city")))
    same_state = bool(site.get("state") and norm(site["state"]) == norm(account.get("billing_state")))
    if not same_state or not (same_zip or same_city):
        return None
    exact_street = bool(street and street == other)
    same_number = bool(street and other and street.split()[0].isdigit() and street.split()[0] == other.split()[0])
    street_sim = similarity(street, other)
    name_sim = similarity(name_key(site.get("name")), name_key(account.get("name")))
    if exact_street and same_zip:
        return (100, "exact street and ZIP")
    if exact_street and same_city:
        return (95, "exact street and city; check ZIP")
    if same_number and direction_norm(site.get("street")) == direction_norm(account.get("billing_street")):
        return (85, "direction-normalized street and ZIP; verify identity" if same_zip else "direction-normalized street and city; check ZIP and identity")
    if same_number and street_sim >= 0.80 and (same_zip or same_city):
        return (85, "similar street with same number and geography")
    if name_sim >= 0.65 and (same_zip or same_city):
        return (50 + round(name_sim * 20), "similar name and geography; verify address")
    return None

def build_rows(locations, snapshot):
    accounts = snapshot["data"]
    if not isinstance(locations, list) or not locations or len(accounts) != snapshot["total"]:
        raise ValueError("Incomplete input; refusing to create a review report")
    urls = [s.get("source_url") for s in locations]
    ids = [a.get("account_id") for a in accounts]
    if not all(urls) or len(set(urls)) != len(urls) or not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or duplicate source URLs or account IDs")
    results = []
    for site in locations:
        matches = []
        for account in accounts:
            item = rank(site, account)
            if item:
                matches.append({"score": item[0], "reason": item[1], "account": account})
        matches.sort(key=lambda m: (-m["score"], m["account"]["account_id"]))
        results.append({"site": site, "candidates": matches})
    return results


def main():
    with open("locations.json", encoding="utf-8") as f:
        locations = json.load(f)
    if isinstance(locations, dict):
        locations = locations.get("locations", locations.get("data"))
    with open("crm_snapshot.json", encoding="utf-8") as f:
        snapshot = json.load(f)
    results = build_rows(locations, snapshot)
    with open("candidates.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    for row in results:
        site = row["site"]
        print(f'\n{site["name"]} | {site["street"]}, {site["city"]} {site["zip"]}')
        if not row["candidates"]:
            print("  NO CANDIDATE - manual search before creating")
        for match in row["candidates"]:
            a = match["account"]
            print(f'  {match["score"]} {a["name"]} | {a["billing_street"]}, {a["billing_city"]} {a["billing_zip"]} | {a["parent_name"]}')
    print(f'\n{len(results)} site locations; {snapshot["total"]} CRM accounts. No CRM writes.')

if __name__ == "__main__":
    main()
