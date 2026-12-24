# Changelog

## 1.4.1 (2026-12-24)

### Fixed

- Updating a running app on Streamlit Community Cloud no longer needs a reboot. The app kept the network of
  the previous version in memory, and the overview stopped with an `AttributeError`.

## 1.4.0 (2026-12-24)

### Changed

- Demand is the rice and wheat issued by each shop according to the public ePOS portal, for the same 12
  months. The earlier workbooks do not match the portal and are used only to reproduce the thesis results.
- The office of every shop is confirmed by ePOS.
- 22 listed shops that issued nothing in 12 months are left out. Plans cover 942 shops.
- The penalty heuristic can also exchange two shops between depots, which it needs now that the depots are
  nearly full.
- All results are recalculated. The saving is 5% by road, and the plan removes an overload of 255%.

### Added

- `scripts/fetch_epos_demand.py`, which downloads the quantities from the portal.
- Data findings on the demand source, closed shops and shops missing from the list.

### Removed

- The rearrangement of the demand records introduced in 1.2.0. ePOS does not support it.

## 1.3.0 (2026-12-24)

### Changed

- The existing depot of the 375 city shops comes from their shop number, which shows the supply office.
  The counts are CRO North 77, CRO South 89 and TSO Kozhikode 209.
- The assumed locations of these shops are dealt out so that each office covers one unbroken area. The
  app, the Excel plans and the PDF reports state that the locations are assumed.
- All results are recalculated. The saving is 13% by road.

### Added

- A list of the 375 city shops to fill in with surveyed coordinates.

### Removed

- The "Recorded codes" and "Existing (modelled)" views. One existing assignment replaces both.

## 1.2.0 (2026-12-23)

### Fixed

- The monthly demand records stood beside the wrong shops. They are moved to the shop they belong to,
  recognised by the supplied mean. The monthly figures of 23 shops without records are estimated.
- The map of the existing assignment no longer mixes the three Kozhikode city depots.

### Changed

- The existing assignment is modelled for the 375 city shops, whose locations look generated, and is
  labelled as a model in the app and the exports. The codes as supplied stay available as "Recorded
  codes".
- All results are recalculated. The saving is 13% by road against the modelled existing assignment.
  Version 1.1.0 reported 18% against the recorded codes.

### Added

- Data findings on the misfiled demand, the city locations and the modelled assignment.

## 1.1.0 (2026-12-23)

### Added

- Road distance from open map data, now the default for assignment, pairing, closures, monthly plans
  and depot sites. A Distance setting switches back to the straight lines of the thesis.
- Shops in isolated places or in water are measured from the nearest reachable road. The Shop locations
  tab lists 39 whose coordinates need checking.
- Capacitated p-median siting by road, so proposed depots always stand on a road.

### Changed

- Saved scenarios record which distance they used.

## 1.0.1 (2026-12-23)

### Fixed

- The entry point is `app.py` again, so existing Streamlit Community Cloud deployments start.
- The database opens on SQLite 3.34, the version on Streamlit Community Cloud. Release 1.0.0 needed
  3.37.

## 1.0.0 (2026-12-23)

First complete release, rebuilt from the Phase 4 scripts and the earlier web app.

### Added

- SQLite database built from the source workbooks, with automatic data checks.
- One penalty function (eq. 3.23) behind every heuristic, and an exact model to measure it against.
- Constrained k-means for new depot sites, with a recommended number of sites.
- Transfer, re-clustering and re-optimisation after a depot closure, for any month.
- Eight-page Streamlit interface with light and dark themes, and Excel and PDF exports.
- Automated tests, including an exact reproduction of the Phase 4 results.

### Changed

- Paired delivery runs are counted once instead of twice.
- Mean demand is calculated from the monthly records.
- The number of new depots comes from a standard elbow rule and the capacity needed.
- Planning uses the selected month instead of the following month.

`docs/VALIDATION.md` explains each change and its effect.
