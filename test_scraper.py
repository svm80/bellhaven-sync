import unittest
from unittest.mock import patch

import scraper

BASE = scraper.BASE


def page(number, total, names):
    return f"<p>Page {number} of 2 \u00b7 {total} communities listed</p>" + "".join(
        f'<a href="/communities/{name}">x</a>' for name in names
    )


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.pages = {
            BASE + "/": '<a href="/communities/home">home</a>',
            BASE + "/communities": page(1, 2, ["a"])
            + '<a href="/communities?page=2">next</a>',
            BASE + "/communities?page=2": page(2, 2, ["b"]),
        }

    def test_complete(self):
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            self.assertEqual(len(scraper.validate_directory()), 2)
            self.assertEqual(len(scraper.discover()), 3)

    def test_missing_metadata(self):
        self.pages[BASE + "/communities"] = '<a href="/communities/a">a</a>'
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            with self.assertRaisesRegex(ValueError, "count missing"):
                scraper.validate_directory()

    def test_inconsistent_pagination(self):
        self.pages[BASE + "/communities?page=2"] = page(1, 2, ["b"])
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            with self.assertRaisesRegex(ValueError, "pagination inconsistent"):
                scraper.validate_directory()

    def test_count_mismatch(self):
        self.pages[BASE + "/communities?page=2"] = page(2, 2, ["a"])
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            with self.assertRaisesRegex(ValueError, "count mismatch"):
                scraper.validate_directory()

    def test_missing_page_link_in_crawl(self):
        self.pages[BASE + "/communities"] = page(1, 2, ["a"])
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            with self.assertRaisesRegex(ValueError, "omit directory entries"):
                scraper.discover()

    def test_page_fetch_failure(self):
        del self.pages[BASE + "/communities?page=2"]
        with patch.object(scraper, "fetch", side_effect=self.pages.__getitem__):
            with self.assertRaises(KeyError):
                scraper.validate_directory()
