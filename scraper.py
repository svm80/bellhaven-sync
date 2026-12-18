"""Read Bellhaven's public exercise pages; never write to the CRM."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

BASE = "https://analyst-assessment-production.up.railway.app"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


class Detail(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current = None
        self.buf = []
        self.label = None
        self.name = ""
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "dt", "dd"):
            self.current = tag
            self.buf = []
        elif tag == "br" and self.current == "dd":
            self.buf.append("\n")
        elif tag == "span" and self.current == "dd" and "".join(self.buf).strip():
            self.buf.append(" | ")

    def handle_data(self, data):
        if self.current:
            self.buf.append(data)

    def handle_endtag(self, tag):
        if tag == self.current:
            value = "".join(self.buf).strip()
            if tag == "h1":
                self.name = value
            elif tag == "dt":
                self.label = value
            elif tag == "dd" and self.label:
                self.fields[self.label] = value
            self.current = None


def fetch(url):
    request = Request(url, headers={"User-Agent": "BellhavenSync/1.0"})
    with urlopen(request, timeout=20) as response:
        if urlsplit(response.url).netloc != urlsplit(BASE).netloc:
            raise ValueError("Unexpected redirect: " + response.url)
        return response.read().decode("utf-8")


def validate_directory():
    first = fetch(BASE + "/communities")
    pattern = r"Page\s+(\d+)\s+of\s+(\d+)\s+\u00b7\s*(\d+)\s+communities listed"
    meta = re.search(pattern, first)
    if not meta:
        raise ValueError("Directory count missing")
    page, pages, count = map(int, meta.groups())
    if page != 1 or not 1 <= pages <= 50 or count < 1:
        raise ValueError("Invalid directory metadata")
    seen = set()
    for number in range(1, pages + 1):
        html = (
            first if number == 1 else fetch(BASE + "/communities?page=" + str(number))
        )
        current = re.search(pattern, html)
        if not current or tuple(map(int, current.groups())) != (number, pages, count):
            raise ValueError("Directory pagination inconsistent")
        parser = Links()
        parser.feed(html)
        for href in parser.hrefs:
            parts = urlsplit(urljoin(BASE + "/communities", href))
            if (
                parts.scheme == "https"
                and parts.netloc == urlsplit(BASE).netloc
                and parts.path.startswith("/communities/")
                and parts.path[13:]
            ):
                seen.add(BASE + parts.path)
    if len(seen) != count:
        raise ValueError("Directory count mismatch")
    return seen


def discover():
    pending = [BASE + "/", BASE + "/communities"]
    visited = set()
    details = set()
    while pending:
        url = pending.pop()
        if url in visited:
            continue
        visited.add(url)
        if len(visited) > 50:
            raise ValueError("Too many index pages")
        parser = Links()
        parser.feed(fetch(url))
        for href in parser.hrefs:
            parts = urlsplit(urljoin(url, href))
            if parts.scheme != "https" or parts.netloc != urlsplit(BASE).netloc:
                continue
            clean = BASE + parts.path + ("?" + parts.query if parts.query else "")
            if parts.path == "/communities":
                if clean not in visited:
                    pending.append(clean)
            elif parts.path.startswith("/communities/") and parts.path[13:]:
                details.add(BASE + parts.path)
    if not validate_directory() <= details:
        raise ValueError("Discovered links omit directory entries")
    if not details:
        raise ValueError("No locations found; refusing to publish an empty result")
    return sorted(details)


def read_location(url):
    parser = Detail()
    parser.feed(fetch(url))
    lines = [
        line.strip()
        for line in parser.fields.get("Address", "").splitlines()
        if line.strip()
    ]
    if len(lines) != 2:
        raise ValueError("Unexpected address on " + url)
    match = re.fullmatch(r"(.+),\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)", lines[1])
    offerings = [
        x.strip()
        for x in parser.fields.get("Care Offerings", "").split("|")
        if x.strip()
    ]
    if not parser.name or not match or not offerings:
        raise ValueError("Missing location data on " + url)
    return {
        "name": parser.name,
        "street": lines[0],
        "city": match[1],
        "state": match[2],
        "zip": match[3],
        "care_offerings": offerings,
        "source_url": url,
        "phone": parser.fields.get("Phone", "").strip(),
    }


def main():
    urls = discover()
    with ThreadPoolExecutor(max_workers=4) as workers:
        locations = list(workers.map(read_location, urls))
    with open("locations.json.tmp", "w", encoding="utf-8") as output:
        json.dump(locations, output, indent=2, ensure_ascii=False)
        output.write("\n")
    import os

    os.replace("locations.json.tmp", "locations.json")
    print(f"Saved {len(locations)} locations to locations.json")


if __name__ == "__main__":
    main()
