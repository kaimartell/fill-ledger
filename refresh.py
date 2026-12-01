#!/usr/bin/env python3
"""Refresh Fill Ledger from the EIA residential fuel history tables."""

from collections import Counter
from datetime import date, datetime
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from build import ROOT, build

PATH = ROOT / "data/history.json"
FIRST_DAY = date(2021, 1, 4)
STATES = ("CT", "MA", "ME", "NH", "NJ", "NY", "PA", "RI", "VT", "US")
FUELS = {"oil": "EPD2F", "propane": "EPLLPA"}
EXPECTED = {(state, fuel) for state in STATES for fuel in FUELS}
MONTH = re.compile(r"\d{4}-[A-Z][a-z]{2}")
PRICE = re.compile(r"\d{1,2}\.\d{3}")
RELEASE = re.compile(r"\bRelease\s+Date:\s*(\d{1,2}/\d{1,2}/\d{4})")
MISSING = {"", "-", "--", "NA", "W"}


class HistoryTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.stack = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.stack.append([[], None])
        elif tag == "td" and self.stack:
            self.stack[-1][1] = []

    def handle_data(self, text):
        self.text.append(text)
        if self.stack and self.stack[-1][1] is not None:
            self.stack[-1][1].append(text)

    def handle_endtag(self, tag):
        if tag == "td" and self.stack:
            row = self.stack[-1]
            if row[1] is not None:
                row[0].append("".join(row[1]).strip())
                row[1] = None
        elif tag == "tr" and self.stack:
            row, _ = self.stack.pop()
            if row and MONTH.fullmatch(row[0]):
                self.rows.append(row)


def parse_history(html):
    table = HistoryTable()
    table.feed(html)
    marker = RELEASE.search(" ".join(table.text))
    if not marker:
        raise ValueError("No EIA release date")
    release = datetime.strptime(marker[1], "%m/%d/%Y").date()
    points = {}
    for month, *cells in table.rows:
        if len(cells) != 10:
            raise ValueError(f"Unexpected number of weekly cells for {month}")
        period = datetime.strptime(month, "%Y-%b")
        if period.year < FIRST_DAY.year:
            continue
        for survey, price in zip(cells[::2], cells[1::2]):
            if price in MISSING:
                continue
            if not PRICE.fullmatch(price):
                raise ValueError(f"Unexpected price {price!r} in {month}")
            when = datetime.strptime(f"{period.year}/{survey}", "%Y/%m/%d").date()
            if (when.month != period.month or when.weekday() != 0 or
                when > release or when in points or not 0 < float(price) < 30):
                raise ValueError(f"Invalid observation {when}")
            if when >= FIRST_DAY:
                points[when] = float(price)
    if not points:
        raise ValueError("No EIA observations")
    return release, [[when.isoformat(), points[when]] for when in sorted(points)]


def source_url(state, fuel):
    area = "NUS" if state == "US" else f"S{state}"
    code = f"W_{FUELS[fuel]}_PRS_{area}_DPG"
    query = urlencode({"f": "W", "n": "PET", "s": code})
    return f"https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?{query}"


def fetch(url):
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "FillLedger/1.0"})
            with urlopen(request, timeout=20) as response:
                if urlsplit(response.url).hostname != "www.eia.gov":
                    raise ValueError("Unexpected EIA source redirect")
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("EIA history page exceeded the expected size")
                return raw.decode("utf-8", errors="replace")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def refreshed(previous, get=fetch):
    prior = {(s["state"], s["fuel"]): s for s in previous["series"]}
    if set(prior) != EXPECTED or len(prior) != len(previous["series"]):
        raise ValueError("Unexpected set of saved fuel series")
    releases = Counter()
    series = []
    for (state, fuel), old in prior.items():
        url = source_url(state, fuel)
        if url != old["source"]:
            raise ValueError(f"Unexpected source for {state} {fuel}")
        release, points = parse_history(get(url))
        releases[release.isoformat()] += 1
        new = dict(points)
        old_points = dict(old["points"])
        overlap = len(new.keys() & old_points.keys())
        if overlap < len(old_points) * .99 or points[-1][0] < old["points"][-1][0]:
            raise ValueError(f"History shrank or moved backward for {state} {fuel}")
        previous_date, previous_price = old["points"][-1]
        for when, price in points:
            if when > previous_date and not .5 <= price / previous_price <= 2:
                raise ValueError(f"Large price change for {state} {fuel} on {when}: {price}")
        series.append({"state": state, "fuel": fuel, "source": url, "points": points})
    if len(releases) != 1:
        raise ValueError(f"EIA series are on different releases: {dict(releases)}")
    release = next(iter(releases))
    if release < previous["release"] or date.fromisoformat(release) > date.today():
        raise ValueError(f"Invalid release date {release}")
    return {
        "source": f"U.S. Energy Information Administration, State Heating Oil and Propane Program ({release})",
        "series": series,
        "release": release,
    }


def refresh(path=PATH, get=fetch):
    previous = json.loads(path.read_text())
    next_archive = refreshed(previous, get)
    if next_archive["release"] == previous["release"] and next_archive["series"] == previous["series"]:
        print(f"EIA {previous['release']}: no changes")
        return False
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        candidate = Path(directory) / "history.json"
        candidate.write_text(json.dumps(next_archive, ensure_ascii=False, separators=(",", ":")) + "\n")
        build(candidate, Path(directory) / "site")
        os.replace(candidate, path)
    print(f"EIA {next_archive['release']}: validated and updated {len(next_archive['series'])} series")
    return True


if __name__ == "__main__":
    refresh()
