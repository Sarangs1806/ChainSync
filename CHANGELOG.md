# Changelog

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
