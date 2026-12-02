import csv
import json
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from build import ROOT, build


class BuildTest(unittest.TestCase):
    def test_public_routes_and_csv_use_the_same_observations(self):
        source = ROOT / "data/history.json"
        records = json.loads(source.read_text())["series"]
        expected = {
            (series["state"], series["fuel"], day, f"{price:.3f}")
            for series in records
            if series["state"] != "US"
            for day, price in series["points"]
        }

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            origin = "https://example.com"
            page_count = build(source, output, origin)

            sitemap = ET.parse(output / "sitemap.xml").getroot()
            pages = list(output.rglob("index.html"))
            self.assertEqual(page_count, len(sitemap))
            self.assertEqual(page_count, len(pages))
            self.assertIn(f"Sitemap: {origin}/sitemap.xml", (output / "robots.txt").read_text())
            self.assertEqual(
                (output / "BingSiteAuth.xml").read_bytes(),
                (ROOT / "BingSiteAuth.xml").read_bytes(),
            )

            prices = output / "data/heating-fuel-prices.csv"
            with prices.open(newline="") as stream:
                actual = [tuple(row.values()) for row in csv.DictReader(stream)]
            self.assertEqual(len(actual), len(expected))
            self.assertEqual(set(actual), expected)

            for page in pages:
                html = page.read_text()
                route = page.relative_to(output).as_posix().removesuffix("index.html")
                self.assertIn(f'<link rel="canonical" href="{origin}/{route}">', html)
                self.assertNotRegex(html, r'<(?:input|select) [^>]*\bname=')
                for link in re.findall(r'(?:href|src)="([^"]+)"', html):
                    url = urlsplit(link)
                    if not url.scheme and url.path:
                        self.assertTrue((page.parent / url.path).is_file(), f"{page}: {link}")

    def test_missing_page_and_state_survey_links(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            build(ROOT / "data/history.json", output, "https://example.com")
            error = (output / "404.html").read_text()
            self.assertIn("Page not found", error)
            self.assertIn('content="noindex,follow"', error)
            self.assertNotIn('rel="canonical"', error)
            self.assertNotIn("/404", (output / "sitemap.xml").read_text())
            for link in re.findall(r'(?:href|src)="([^"]+)"', error):
                path = urlsplit(link).path
                if path:
                    self.assertTrue(path.startswith("/"), link)
                    self.assertTrue((output / path.lstrip("/")).exists(), link)
            for slug, name, url in (
                ("maine", "Maine", "https://www1.maine.gov/energy/heating-fuel-prices"),
                ("massachusetts", "Massachusetts", "https://www.mass.gov/info-details/massachusetts-home-heating-fuels-prices"),
            ):
                page = (output / "states" / slug / "index.html").read_text()
                self.assertIn(f'<a href="{url}">{name} state survey</a>', page)

    def test_state_survey_citations_cover_every_observation_date(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            build(ROOT / "data/history.json", output, "https://example.com")
            page = (output / "states/maine/index.html").read_text()
            with (output / "data/maine.csv").open(newline="") as stream:
                dates = {row["survey_date"] for row in csv.DictReader(stream)}
            self.assertTrue(dates)
            self.assertCountEqual(re.findall(r'id="survey-([0-9-]+)"', page), dates)
            for day in dates:
                self.assertIn(f'<a href="#survey-{day}"><time datetime="{day}">', page)
            latest = max(dates)
            self.assertIn(f'<a href="#survey-{latest}">Link to', page)
            self.assertIn("Maine residential survey, U.S. Energy Information Administration.", page)

    def test_preview_disables_indexing(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            build(ROOT / "data/history.json", output)
            self.assertIn("noindex,follow", (output / "index.html").read_text())
            self.assertIn("Disallow: /", (output / "robots.txt").read_text())
            self.assertFalse((output / "sitemap.xml").exists())


if __name__ == "__main__":
    unittest.main()
