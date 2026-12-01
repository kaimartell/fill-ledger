# Fill Ledger

Compare a residential heating oil or propane delivery with a dated state survey from the U.S. Energy Information Administration. The public release contains the survey archive and the site generator. It does not contain household delivery records.

## Data

The initial archive starts January 4, 2021. Survey dates, prices in US dollars per gallon, and each series' original URL are in `data/history.json`. The source release date is stored separately from observation dates. Prices exclude taxes. Historical values may be revised by EIA. [EIA survey](https://www.eia.gov/petroleum/heatingoilpropane/) · [Data reuse](https://www.eia.gov/about/copyrights_reuse.php)

## Build

Run `python3 build.py` for a local preview in `dist/`. For production, set `SITE_URL` to the verified public origin when building. Run `python3 -m unittest discover -s tests` before release.
