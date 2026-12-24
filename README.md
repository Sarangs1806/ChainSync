# PDS Resilience Platform

A planning tool for the Public Distribution System (PDS) in Kozhikode district, Kerala. It assigns 964
ration shops to 6 depots so that road distance is short and no depot exceeds its capacity, and
shows what happens when a depot closes, demand changes or new depots are built.

![Depot assignment page](docs/images/assignment.png)

## What it does

| Page | Question it answers |
|---|---|
| Overview | Which depot should supply each shop, and how full is each depot? |
| Depot assignment | How do the existing, nearest, penalty and exact plans compare, and what does a more even load cost? |
| Depot sites | Where should depots be, and how many are needed? |
| Depot closures | Where do the shops go when a depot closes? |
| Monthly demand | Does the plan hold in every month? |
| Shops and stock | Which depot supplies this shop, and how much stock is left this month? |
| Data and checks | What was found in the source data, which shop locations look wrong, and do the earlier results reproduce? |
| Method | The equations, defaults, limits and references |

Plans can be downloaded as Excel workbooks, and closure scenarios as PDF reports.

## Results on mean monthly demand

| Plan | Road distance | Straight line | Fullest depot, by road |
|---|---:|---:|---:|
| Existing (modelled) | 13,585 km | 10,672 km | 95% |
| Nearest depot, capacity ignored | 11,342 km | 8,709 km | 137% |
| **Penalty heuristic** | **11,777 km** | **9,053 km** | **100%** |
| Exact optimum | 11,659 km | 8,953 km | 100% |

The existing assignment is **modelled** for the 375 shops of the three Kozhikode city depots, because
their locations in the source data look generated. All distances for these shops are provisional until
surveyed coordinates are available.

The thesis measures straight lines. The app measures by road unless the Distance setting is changed.
Some of these figures differ from the thesis, and some points in the source data need confirmation.
Read [docs/VALIDATION.md](docs/VALIDATION.md) before quoting them.

## Run it

Python 3.11 or later is required.

Windows:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

macOS or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Then open http://localhost:8501. The database is included, so no other setup is needed. The
background map needs an internet connection; everything else works offline.

`requirements-lock.txt` lists the exact versions the project was tested with on Python 3.13.

## Deploy to Streamlit Community Cloud

Push the whole folder to GitHub, including `src/` and everything in `data/`, and set the main file path
to `app.py`. Do not rename `app.py` afterwards: the platform finds the app by that name.

Saved scenarios and recorded stock sales are shared by all visitors to a deployed app, and are lost
when the platform restarts it.

## Folder structure

```
app.py                  Entry point and navigation
app_pages/              One file per page
src/pds_resilience/     Planning engine, independent of the interface
    geo, network        Straight-line distances and the network model
    roads               Road distances from open map data
    assignment, exact   Penalty heuristic and integer programme
    pairing, planning   Delivery pairing and plan measures
    siting              Capacitated clustering for new depot sites
    scenario, tradeoff  Closures, monthly demand and trade-off curves
    alignment, baseline Demand realignment and the modelled existing assignment
    database, quality   Database build and data checks
    validation          Reproduction of the Phase 4 results
    reports/, ui/       Excel and PDF exports, charts and maps
data/raw/               Source workbooks
data/roads/             Road distances between all depots and shops
data/pds_network.db     Database built from these files
database/schema.sql     Database definition
scripts/                Commands that rebuild the road distances and the database
tests/                  Automated tests
docs/                   Method, validation and data dictionary
```

## Use the engine from Python

After `pip install -e .`:

```python
from pds_resilience.config import PlannerConfig
from pds_resilience.database import load_network
from pds_resilience.planning import Method, make_plan
from pds_resilience.scenario import Response, run_scenario

network = load_network()
baseline = make_plan(network, Method.HEURISTIC, PlannerConfig())
closure = run_scenario(network, baseline, "2025-01", closed=("CSK",), response=Response.RECLUSTER)

print(f"{closure.moved} shops move, {closure.extra_direct_km:+,.0f} km")
```

## Develop

```
pip install -e ".[dev]"
pytest
ruff check .
mypy
```

To use new demand data, replace the workbooks in `data/raw/`, keep the column names, and run
`python scripts/build_database.py`.

After correcting or adding a shop or depot location, measure the road distances again first. This
downloads about 50 MB and takes a minute or two:

```
pip install -e ".[roads]"
python scripts/build_road_distances.py
python scripts/build_database.py
```

## Documents

- [Method](docs/METHODOLOGY.md)
- [Validation and differences from the thesis](docs/VALIDATION.md)
- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Changelog](CHANGELOG.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
