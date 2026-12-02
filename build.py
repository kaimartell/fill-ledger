"""Build Fill Ledger with Python's standard library. SITE_URL enables indexing."""
import csv
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
FUELS = {"oil": "Heating oil", "propane": "Propane"}
NAMES = dict(line.split("|") for line in """
CT|Connecticut
ME|Maine
MA|Massachusetts
NH|New Hampshire
NJ|New Jersey
NY|New York
PA|Pennsylvania
RI|Rhode Island
VT|Vermont
DE|Delaware
MD|Maryland
""".strip().splitlines())
OIL = "https://www.eia.gov/dnav/pet/PET_PRI_WFR_A_EPD2F_PRS_DPGAL_W.htm"
PROPANE = "https://www.eia.gov/dnav/pet/PET_PRI_WFR_A_EPLLPA_PRS_DPGAL_W.htm"
SURVEY = "https://www.eia.gov/petroleum/heatingoilpropane/faq_datausers.php"
RIGHTS = "https://www.eia.gov/about/copyrights_reuse.php"
STATE_SURVEYS = {
    "ME": "https://www1.maine.gov/energy/heating-fuel-prices",
    "MA": "https://www.mass.gov/info-details/massachusetts-home-heating-fuels-prices",
}


def parse_base(raw):
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise ValueError("SITE_URL must be an HTTPS base URL")
    return raw.rstrip("/")


def day(iso):
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def slug(st):
    return NAMES[st].lower().replace(" ", "-")


def fixed(value, precision=3):
    step = Decimal(1).scaleb(-precision)
    return format(Decimal(str(value)).quantize(step, rounding=ROUND_HALF_UP), "f")


def dollars(value):
    return "$" + fixed(value)


def read_data(path):
    payload = json.loads(path.read_text())
    release = payload["release"]
    date.fromisoformat(release)
    model = defaultdict(dict)
    for row in payload["series"]:
        st, fuel, points = row["state"], row["fuel"], row["points"]
        if st not in NAMES:
            continue
        if fuel not in FUELS or fuel in model[st] or not points:
            raise ValueError(f"Bad or repeated series {st} {fuel}")
        seen = {}
        for iso, n in points:
            date.fromisoformat(iso)
            if iso > release or iso in seen or isinstance(n, bool) or not isinstance(n, (int,float)) or not math.isfinite(n) or n <= 0:
                raise ValueError(f"Bad {st} {fuel} observation on {iso}")
            seen[iso] = n
        model[st][fuel] = sorted(seen.items())
    if not model:
        raise ValueError("No supported observations")
    return release, dict(sorted(model.items(), key=lambda item: NAMES[item[0]]))


def coverage(model):
    return max(points[-1][0] for fuels in model.values() for points in fuels.values())


def obs_at(fuels, fuel, target):
    return next((value for iso,value in reversed(fuels.get(fuel, [])) if iso == target), None)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def csv_data(model):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["state", "fuel", "survey_date", "usd_per_us_gallon_before_tax"])
    for st, fuels in model.items():
        for fuel, points in sorted(fuels.items()):
            writer.writerows((st, fuel, iso, fixed(value)) for iso, value in points)
    return out.getvalue()


def shell(title, desc, content, route, base, release, *, model=None, dataset=None):
    if route is None:
        # Cloudflare may serve this document at a missing URL of any depth.
        prefix = "/"
    else:
        segments = route.strip("/")
        prefix = "../" * len(segments.split("/")) if segments else "./"
    canonical = base + route if base and route is not None else ""
    seo = f'<link rel="canonical" href="{escape(canonical)}"><meta property="og:url" content="{escape(canonical)}">' if canonical else '<meta name="robots" content="noindex,follow">'
    if route == "/" and base == "https://fill-ledger.pages.dev":
        seo += '<meta name="google-site-verification" content="LD92lyF1XmwgBOnWOM5zxcOJWjHwifJhGuU_inhjOyo">'
    if dataset and base:
        structured = {"@context":"https://schema.org","@type":"Dataset","name":title,"description":desc,"url":canonical,
                      "creator":{"@type":"Organization","name":"Fill Ledger"},"isBasedOn":[OIL,PROPANE],"isAccessibleForFree":True,
                      "distribution":{"@type":"DataDownload","encodingFormat":"text/csv","contentUrl":base + dataset}}
        seo += '<script type="application/ld+json">' + json.dumps(structured).replace("<", "\\u003c") + '</script>'
    script = ""
    if model:
        packed = json.dumps(model, separators=(",",":")).replace("<", "\\u003c")
        script = f'<script type="application/json" id="observations">{packed}</script><script src="{prefix}assets/compare.js" defer></script>'
    method_current = ' aria-current="page"' if route == "/method/" else ""
    home_current = ' aria-current="page"' if route == "/" else ""
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | Fill Ledger</title><meta name="description" content="{escape(desc)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Fill Ledger">
<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(desc)}">{seo}
<link rel="icon" href="{prefix}assets/favicon.svg" type="image/svg+xml"><link rel="stylesheet" href="{prefix}assets/ledger.css"></head>
<body><a class="skip" href="#main">Skip to content</a>
<header class="mast"><div class="wrap mast-inner"><a class="wordmark" href="{prefix}index.html">Fill Ledger</a>
<nav aria-label="Main"><a href="{prefix}index.html"{home_current}>State prices</a><a href="{prefix}method/index.html"{method_current}>Method</a></nav></div></header>
<main id="main" class="wrap">{content}</main><footer><div class="wrap foot-inner"><p>Source: U.S. Energy Information Administration · {day(release)} release</p>
<a href="{prefix}method/index.html#privacy">Privacy</a></div></footer>{script}</body></html>'''


def intro(title, latest):
    return f'''<div class="intro"><h1>{title}</h1><p>Residential prices per U.S. gallon, before tax. Surveyed <time datetime="{latest}">{day(latest)}</time>.</p><a class="mobile-check" href="#compare">Check a delivery price</a></div>
<p class="warning" hidden data-freshness="{latest}">The latest survey shown here is {day(latest)}. A newer release may be available from EIA.</p>'''


def form(model, latest, state=None):
    states = [f'<option value="{st}"{" selected" if st == state else ""}>{NAMES[st]}</option>' for st in model]
    if state is None:
        states.insert(0,'<option value="">Choose a state</option>')
    return f'''<form id="compare" data-last="{latest}" autocomplete="off"><h2>Check a delivery price</h2>
<div class="formrow"><div class="field"><label for="state">State</label><select id="state" required>{''.join(states)}</select></div>
<div class="field"><label for="fuel">Fuel</label><select id="fuel"><option value="oil">Heating oil</option><option value="propane">Propane</option></select></div></div>
<div class="formrow"><div class="field"><label for="delivery">Delivery date</label><input type="date" id="delivery" required></div>
<div class="field"><label for="price">Pre-tax $/gal</label><input id="price" type="number" inputmode="decimal" min="0.001" step="0.001" placeholder="e.g. 5.250" required></div></div>
<div class="formrow"><div class="field"><label for="gallons">Gallons <span>(optional)</span></label><input type="number" inputmode="decimal" id="gallons" min="0.001" step="any"></div></div>
<button type="submit">Compare price</button><div class="compare-result" id="result" role="status" aria-live="polite"></div>
<p class="caption">Use the unit price before taxes and delivery fees.</p></form>
<noscript><style>#compare{{display:none}}</style><p class="noscript">The calculator uses JavaScript. The CSV includes each survey date and price for manual comparisons.</p></noscript>'''


def index_page(model, release, base):
    latest = coverage(model)
    rows = []
    for st, fuels in model.items():
        vals = [obs_at(fuels, f, latest) for f in FUELS]
        cells = "".join(f'<td class="num">{dollars(v) if v is not None else "—"}</td>' for v in vals)
        rows.append(f'<tr><th scope="row"><a href="states/{slug(st)}/index.html">{NAMES[st]}</a></th>{cells}</tr>')
    table = f'''<section aria-labelledby="state-prices"><h2 id="state-prices">State averages</h2>
<p class="meta">Dollars per gallon</p><table><caption class="sr">Residential fuel prices for {day(latest)}</caption>
<thead><tr><th scope="col">State</th><th class="num" scope="col">Heating oil</th><th class="num" scope="col">Propane</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<div class="last-line"><a href="data/heating-fuel-prices.csv" download>Download all survey prices (CSV)</a></div></section>'''
    text = intro("Heating oil &amp; propane prices",latest) + '<div class="twocol">' + table + '<aside aria-label="Delivery price comparison">' + form(model,latest) + '</aside></div>'
    return shell("Heating oil and propane prices by state","Compare a residential fuel delivery with the state average for its survey week. Historical EIA prices, before tax.",text,"/",base,release,model=model,dataset="/data/heating-fuel-prices.csv")


def season_start(year):
    first = date(year,10,1)
    return first + timedelta(days=(-first.weekday())%7)


def winter_year(iso):
    dt = date.fromisoformat(iso)
    return dt.year if dt.month >= 10 else dt.year-1


def winter_weeks(points, year):
    start = season_start(year)
    end = date(year+1,3,31)
    out = {}
    for iso,value in points:
        d = date.fromisoformat(iso)
        if start <= d <= end:
            out[(d-start).days//7] = (iso,value)
    return out


def season_name(year):
    return f"{year}–{str(year+1)[-2:]}"


def chart(fuel, points, year):
    curr, prior = winter_weeks(points,year), winter_weeks(points,year-1)
    values = [price for lookup in (curr,prior) for _,price in lookup.values()]
    if not values:
        return ""
    lo = math.floor(min(values)*2)/2
    hi = math.ceil(max(values)*2)/2
    if hi <= lo: hi += .5
    width,height,left,right,top,bottom = 450,170,43,438,15,135
    x = lambda week: left+(right-left)*week/26
    y = lambda price: bottom-(bottom-top)*(price-lo)/(hi-lo)
    lines = []
    for tick in (lo,(lo+hi)/2,hi):
        lines.append(f'<line x1="{left}" x2="{right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#d3d9d5"/><text x="{left-5}" y="{y(tick)+4:.1f}" text-anchor="end">${tick:.2f}</text>')
    for week in (1,5,10,15,20,25):
        lines.append(f'<text x="{x(week-1):.1f}" y="{bottom+20}" text-anchor="middle">{week}</text>')
    for lookup,color,dash in ((prior,"#526a61",' stroke-dasharray="5 4"'),(curr,"#78352b","")):
        d = []
        for w,(_,v) in sorted(lookup.items()):
            command = 'L' if w-1 in lookup else 'M'
            d.append(f'{command}{x(w):.1f},{y(v):.1f}')
            if w-1 not in lookup and w+1 not in lookup:
                lines.append(f'<circle cx="{x(w):.1f}" cy="{y(v):.1f}" r="2.8" fill="{color}"/>')
        if d:
            lines.append(f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="2.8"{dash}/>')
    legends = ''
    if curr: legends += f'<span class="key">{season_name(year)}</span>'
    if prior: legends += f'<span class="key prior">{season_name(year-1)}</span>'
    return f'''<figure><h3>{FUELS[fuel]}</h3><svg viewBox="0 0 {width} {height}" role="img" aria-labelledby="chart-title-{fuel}" xmlns="http://www.w3.org/2000/svg">
<title id="chart-title-{fuel}">{FUELS[fuel]} dollars per gallon by heating-season week. Survey values appear in the table below.</title>
<g font-family="Arial,sans-serif" font-size="13" fill="#4f5c56">{''.join(lines)}</g></svg><figcaption class="chart-foot">{legends}</figcaption></figure>'''


def survey_table(name, fuels):
    prices = {f:dict(points) for f,points in fuels.items()}
    dates = sorted({d for points in fuels.values() for d,_ in points}, reverse=True)
    if not dates:
        return ""
    rows = []
    for d in dates:
        cells = ''.join(f'<td class="num">{dollars(prices[f][d]) if d in prices.get(f, {}) else "—"}</td>' for f in FUELS)
        rows.append(f'<tr id="survey-{d}"><th scope="row"><a href="#survey-{d}"><time datetime="{d}">{day(d)}</time></a></th>{cells}</tr>')
    return f'''<details class="details-wrap"><summary>Survey dates and prices</summary><table><caption>{name} residential survey, U.S. Energy Information Administration. Dollars per gallon before tax.</caption><thead><tr><th scope="col">Survey date</th><th scope="col" class="num">Heating oil</th><th scope="col" class="num">Propane</th></tr></thead><tbody>{''.join(rows)}</tbody></table></details>'''


def state_page(st, fuels, release, base):
    latest = coverage({st:fuels})
    name = NAMES[st]
    rows = []
    for f, lab in FUELS.items():
        value = obs_at(fuels,f,latest)
        prior = obs_at(fuels,f,(date.fromisoformat(latest)-timedelta(days=7)).isoformat())
        change="—"
        if value is not None and prior is not None:
            diff=Decimal(str(value))-Decimal(str(prior))
            change=("+" if diff > 0 else "−" if diff < 0 else "") + "$" + fixed(abs(diff))
        rows.append(f'<tr><th scope="row">{lab}</th><td class="num">{dollars(value) if value is not None else "—"}</td><td class="num">{change}</td></tr>')
    text = f'<p class="crumb"><a href="../../index.html">All states</a></p>' + intro(f"{name} heating fuel prices",latest)
    survey_link = ""
    if st in STATE_SURVEYS:
        survey_link = f'<a href="{STATE_SURVEYS[st]}">{name} state survey</a>'
    text += f'''<div class="twocol"><section><h2>State averages</h2><p class="meta">Dollars per gallon</p>
<table><caption class="sr">{name} residential prices for {day(latest)}</caption><thead><tr><th scope="col">Fuel</th><th class="num" scope="col">Price</th><th class="num" scope="col">Week change</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p class="meta">Week change compares surveys seven days apart. A dash means a survey value is unavailable.</p>
<div class="last-line"><a href="#survey-{latest}">Link to {day(latest)} survey</a><a href="../../data/{slug(st)}.csv" download>Download {name} history (CSV)</a>{survey_link}</div></section><aside aria-label="Delivery price comparison">{form({st:fuels},latest,st)}</aside></div>'''
    yr = winter_year(latest)
    charts = ''.join(chart(f, fuels[f], yr) for f in FUELS if f in fuels)
    text += f'''<section class="section"><h2>Heating seasons compared</h2><p class="small">Dollars per gallon by survey week. Week 1 starts on the first Monday in October.</p>
<div class="chartgrid">{charts}</div>{survey_table(name, fuels)}</section>'''
    return shell(f"{name} heating oil and propane prices",f"Look up {name} residential heating fuel prices by delivery date. Compare weekly oil and propane surveys and download price history.",text,f"/states/{slug(st)}/",base,release,model={st:fuels},dataset=f"/data/{slug(st)}.csv")


def method(release,base,model):
    first = min(p[0][0] for fuels in model.values() for p in fuels.values())
    latest = coverage(model)
    content = f'''<div class="intro"><h1>Sources &amp; method</h1></div><article class="reading">
<h2>What the prices measure</h2><p>Fill Ledger publishes U.S. Energy Information Administration (EIA) survey averages for residential heating oil and propane. Prices are dollars per U.S. gallon before taxes. EIA asks suppliers for credit prices and prefers automatic-delivery prices. Cash discounts, order size and delivery terms can affect what a household pays.</p>
<p>The <a href="{OIL}">heating oil</a> and <a href="{PROPANE}">propane</a> tables come from EIA’s State Heating Oil and Propane Program. EIA surveys prices weekly from October through March. In April 2024 it began monthly surveys for April through September. Release dates can shift around holidays. <a href="{SURVEY}">EIA survey notes</a>.</p>
<h2>Comparing a delivery</h2><p>Enter the delivery date and unit price before taxes and separate fees. The calculator uses the last available survey on or before that date for the selected state and fuel. It allows up to nine days between the survey and delivery. For deliveries and surveys both in April–September from 2024 onward, the limit is 35 days.</p>
<p>The difference per gallon equals the receipt price minus the survey average. Entering gallons also gives the dollar difference for that delivery. A state average combines suppliers and contracts. Differences can reflect local freight, tank arrangements, account terms and quantity. Oil and propane contain different amounts of energy per gallon.</p>
<h2>Historical data</h2><p>Available observations span {day(first)} to {day(latest)} across the published series. Coverage varies by state and fuel. Charts align each October–March season at its first Monday and leave missing weeks blank. The CSV files include the available off-season observations. Later releases may revise earlier prices.</p>
<p>Source: U.S. Energy Information Administration, {day(release)} release. Fill Ledger is independently published. <a href="{RIGHTS}">EIA reuse terms</a>.</p>
<h2 id="privacy">Privacy</h2><p>The price comparison runs in your browser. The form sends no receipt data to a server and saves no entries. Cloudflare hosts the site and collects aggregate traffic and page performance through Web Analytics.</p>
<h2>Corrections</h2><p><a href="https://github.com/kaimartell/fill-ledger/issues">Report a data or site issue</a>. Include the state, fuel and survey date. Keep receipts and account details private.</p>
</article>'''
    return shell("Sources, method and privacy","Survey definitions, date matching, calculation methods and privacy for Fill Ledger.",content,"/method/",base,release)


def build(source, target, base=""):
    release, model = read_data(source)
    for f in ("ledger.css","compare.js","favicon.svg"):
        (target/"assets").mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/"assets"/f,target/"assets"/f)
    shutil.copyfile(ROOT/"BingSiteAuth.xml", target/"BingSiteAuth.xml")
    write(target/"index.html",index_page(model,release,base))
    write(target/"method/index.html",method(release,base,model))
    missing = '<div class="intro"><h1>Page not found</h1><p><a href="/">Browse state fuel prices</a></p></div>'
    write(target/"404.html", shell("Page not found", "Find state fuel prices on Fill Ledger.",
                                  missing, None, base, release))
    write(target/"data/heating-fuel-prices.csv",csv_data(model))
    write(target/"status.json", json.dumps({"release": release, "latest_survey": coverage(model)}) + "\n")
    paths=["/","/method/"]
    for st, fuels in model.items():
        path = f"/states/{slug(st)}/"
        paths.append(path)
        write(target/path.strip("/")/"index.html",state_page(st,fuels,release,base))
        write(target/"data"/(slug(st)+".csv"),csv_data({st:fuels}))
    if base:
        locations=''.join('<url><loc>'+escape(base+p)+'</loc></url>' for p in paths)
        write(target/"sitemap.xml",'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+locations+'</urlset>')
        write(target/"robots.txt", "User-agent: *\nAllow: /\nSitemap: "+base+"/sitemap.xml\n")
    else:
        write(target/"robots.txt","User-agent: *\nDisallow: /\n")
    return len(paths)


if __name__ == "__main__":
    base = parse_base(os.environ.get("SITE_URL") or os.environ.get("BASE_URL",""))
    source = ROOT/"data/history.json"
    target = ROOT/"dist"
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        staging = Path(tmp)/"site"
        pages = build(source,staging,base)
        backup = Path(tmp)/"previous"
        if target.exists(): target.rename(backup)
        try:
            staging.rename(target)
        except OSError:
            if backup.exists(): backup.rename(target)
            raise
    print(f"Built {pages} pages in {target}")
