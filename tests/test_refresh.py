from datetime import date
from html import escape
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from refresh import PATH, parse_history, refresh, refreshed


def eia_page(points, release="11/25/2026"):
    months = {}
    for day, price in points:
        when = date.fromisoformat(day)
        months.setdefault(when.strftime("%Y-%b"), []).extend(
            [when.strftime("%m/%d"), f"{price:.3f}"]
        )
    rows = []
    for month, values in months.items():
        cells = [month, *values, *([""] * (10 - len(values)))]
        rows.append("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in cells) + "</tr>")
    return ("<table>" + "".join(rows) + "</table>" +
            f"<div>Release Date: <span>{release}</span></div>")


class RefreshTest(unittest.TestCase):
    def setUp(self):
        self.saved = json.loads(PATH.read_text())
        self.release = date.fromisoformat(self.saved["release"]).strftime("%m/%d/%Y")
        self.sources = {row["source"]: row["points"] for row in self.saved["series"]}

    def test_parses_dates_and_prices_with_blank_weeks(self):
        points = [["2026-10-05", 5.976], ["2026-11-23", 5.563]]
        self.assertEqual(parse_history(eia_page(points)), (date(2026, 11, 25), points))

    def test_matches_each_saved_series(self):
        fetched = refreshed(self.saved, lambda url: eia_page(self.sources[url], self.release))
        self.assertEqual(fetched["release"], self.saved["release"])
        self.assertEqual(fetched["series"], self.saved["series"])

    def test_invalid_response_preserves_the_last_valid_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "history.json"
            original = PATH.read_bytes()
            archive.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "No EIA release date"):
                refresh(archive, lambda url: "<html>Unavailable</html>")
            self.assertEqual(archive.read_bytes(), original)

    def test_rejects_an_incomplete_series(self):
        with self.assertRaisesRegex(ValueError, "History shrank"):
            refreshed(self.saved, lambda url: eia_page(self.sources[url][-8:], self.release))

    def test_revision_replaces_archive_only_after_a_successful_build(self):
        source, original_points = next(iter(self.sources.items()))
        when, price = original_points[0]
        revised_points = [[when, round(price + 0.001, 3)], *original_points[1:]]

        def get(url):
            return eia_page(revised_points if url == source else self.sources[url], self.release)

        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "history.json"
            original = PATH.read_bytes()
            archive.write_bytes(original)
            with patch("refresh.build", side_effect=OSError("Build interrupted")):
                with self.assertRaisesRegex(OSError, "Build interrupted"):
                    refresh(archive, get)
            self.assertEqual(archive.read_bytes(), original)

            self.assertTrue(refresh(archive, get))
            revised = json.loads(archive.read_text())
            self.assertEqual(revised["release"], self.saved["release"])
            self.assertEqual(revised["series"][0]["points"], revised_points)


if __name__ == "__main__":
    unittest.main()
