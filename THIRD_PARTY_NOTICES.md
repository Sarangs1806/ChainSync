# Third-party notices

This project uses the packages below. They are installed separately and are not part of this
repository. Each keeps its own licence.

| Package | Licence |
|---|---|
| folium | MIT |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| openpyxl | MIT |
| pandas | BSD-3-Clause |
| plotly | MIT |
| reportlab | BSD |
| scikit-learn | BSD-3-Clause |
| scipy | BSD-3-Clause |
| streamlit | Apache-2.0 |
| streamlit-folium | MIT |
| xlsxwriter | BSD-2-Clause |

SciPy includes the HiGHS optimisation solver (MIT licence).

The maps use [Leaflet](https://leafletjs.com) (BSD 2-Clause licence) and background tiles from
[OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap contributors, whose data is
available under the Open Database License. The attribution shown on every map must stay visible. A
public website with heavy traffic should use a commercial or self-hosted tile service, as the
[OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/) requires.

## Road and water data

The files in `data/roads/` are derived from the transportation and base themes of
[Overture Maps](https://docs.overturemaps.org/attribution/), which include data © OpenStreetMap
contributors and TomTom. They are available under the
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Rebuilding them also uses
pyarrow (Apache-2.0), s3fs (BSD-3-Clause) and Shapely (BSD-3-Clause).
