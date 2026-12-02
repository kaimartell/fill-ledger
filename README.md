# Fill Ledger

Compare a residential heating oil or propane delivery with a dated state survey from the U.S. Energy Information Administration. The public release contains the survey archive and the site generator. It does not contain household delivery records.

[Compare a delivery on Fill Ledger](https://fill-ledger.pages.dev/) or [see the November 30 Maine survey](https://fill-ledger.pages.dev/states/maine/#survey-2026-11-30).

## Data

The initial archive starts January 4, 2021. Survey dates, prices in US dollars per gallon, and each series' original URL are in `data/history.json`. The source release date is stored separately from observation dates. Prices exclude taxes. Historical values may be revised by EIA. [EIA survey](https://www.eia.gov/petroleum/heatingoilpropane/) · [Data reuse](https://www.eia.gov/about/copyrights_reuse.php)

## Build

Run `python3 build.py` for a local preview in `dist/`. For production, set `SITE_URL` to the verified public origin when building. Run `python3 -m unittest discover -s tests` before release.

## Refresh

Run `python3 refresh.py` to fetch the official historical series. The command validates all 20 series and builds the site from the candidate archive before replacing `data/history.json`. If a source fails or validation rejects the data, keep the current archive and inspect the error. The GitHub workflow runs Wednesdays and Thursdays at 20:23 UTC on the public main branch. It pushes only a validated archive change.

Run `node --test tests/compare.test.js` for the price comparison tests.

## Hosting

For Git-backed Cloudflare Pages, use `main` as the production branch, `python3 build.py` as the build command and `dist` as the output directory. Set production `SITE_URL` to the assigned public URL. Verify a manual workflow and the first scheduled data change. If publication serves incorrect data, roll back to the preceding Pages deployment and fix or revert the source commit on main.
