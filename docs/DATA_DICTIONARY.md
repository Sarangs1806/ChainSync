# Data dictionary

`data/pds_network.db` is an SQLite 3 database built from the files in `data/raw/`. Never edit it
by hand. Change a source file, then run:

```
python scripts/build_database.py
```

The build checks column names, blanks, ranges and keys, and replaces the old database only when the
new one is complete. The definition is in `database/schema.sql`.

## Tables

### `depot` (6 rows)

| Column | Type | Description |
|---|---|---|
| `depot_code` | text, key | CNK, CSK, TKD, KYD, VDK or TSY |
| `name` | text | Depot name |
| `location` | text | Godown name in the source |
| `latitude`, `longitude` | real | Degrees |
| `capacity_kg` | real | Capacity per month, kg |
| `sort_order` | integer | Order in the source file |

### `shop` (964 rows)

Every shop in the project's list. 22 of them issued nothing in any month and are left out of the plans.

| Column | Type | Description |
|---|---|---|
| `shop_id` | text, key | Local shop code, or the ePOS number where no local code exists |
| `epos_id` | text | ePOS shop number |
| `latitude`, `longitude` | real | Degrees |
| `location_from` | text | Shop code beside this location in the workbook. It differs from `shop_id` only for city shops, whose locations are assumed; see `docs/VALIDATION.md`, section 2.4 |
| `existing_depot_code` | text, refers to `depot` | Depot of the office the shop belongs to |
| `source_mean_demand_kg` | real | Mean demand in the earlier workbook. Used only to reproduce the earlier results; see section 2.2 |
| `source_row` | integer | Row order in the source file |

### `monthly_demand` (11,568 rows)

| Column | Type | Description |
|---|---|---|
| `shop_id` | text, key, refers to `shop` | Shop |
| `period` | text, key | Month as `YYYY-MM`, from 2024-09 to 2025-08 |
| `demand_kg` | real | Rice and wheat issued in that month according to ePOS, kg |
| `source_demand_kg` | real | Figure for this shop in the earlier workbook. Used only to reproduce the earlier results |

### `road_distance_sample` (30 rows)

Straight-line and road distances, in km, from the Koyilandy depot to 30 of its shops.

### `road_access` (970 rows)

Where each depot and shop joins the road network.

| Column | Type | Description |
|---|---|---|
| `place_id` | text, key | Depot code or shop code |
| `kind` | text | `depot` or `shop` |
| `road_latitude`, `road_longitude` | real | Joining point, degrees |
| `gap_m` | real | Straight distance from the recorded location to the joining point, metres |
| `road_class`, `road_name` | text | Road at the joining point |
| `water` | text | Water body that contains the recorded location, or empty |

### `source_file` (6 rows)

Name, SHA-256 checksum, row count and purpose of each source file.

### `data_finding`

Results of the automatic data checks: severity, title, evidence and how it was handled.

## Views

| View | Content |
|---|---|
| `v_shop_mean_demand` | Mean and peak monthly demand of each shop |
| `v_monthly_total` | Total demand of each month |

## Demand from ePOS

`data/raw/epos_monthly_demand.csv` is made by `scripts/fetch_epos_demand.py` from the public offtake report
of the ePOS portal. It has one row per shop and month, for every shop of the district (12,713 rows):

| Column | Content |
|---|---|
| `period` | Month as `YYYY-MM` |
| `office_code` | ePOS code of the supply office: 57 CNK, 58 CSK, 59 TKD, 60 KYD, 61 VDK, 78 TSY |
| `epos_id` | ePOS shop number |
| `issued_kg` | Rice and wheat issued to card holders, all categories |
| `delivered_kg` | Rice and wheat received by the shop, columns RECEIPT and EXTRA |

## Source workbooks

| File | Original in Phase 4 | Content |
|---|---|---|
| `depot_capacity.xlsx` | `Kozhikode depot capacity.xlsx` | Depot locations and capacities |
| `shop_static_demand.xlsx` | `Full list with demand without splitting.xlsx` | Shop locations, depot codes, earlier mean demand |
| `shop_monthly_demand.xlsx` | `Monthly demand shop.xlsx` | Earlier demand of each shop by month |
| `shop_id_crosswalk.xlsx` | `Updated remaining coordinates.xlsx` | Local shop codes and ePOS numbers |
| `road_distance_sample.xlsx` | `Distance.xlsx` | Road distances for 30 shops |

The files are byte-for-byte copies of the originals under clearer names.

## Road distances

`data/roads/` is made by `scripts/build_road_distances.py` from Overture Maps data:

| File | Content |
|---|---|
| `road_matrix.npz` | Metres by road between all 970 locations (`metres`, rows are the start), their codes (`place_id`) and the data release (`release`) |
| `road_access.csv` | Source of the `road_access` table |

They are derived from OpenStreetMap and other open data, and are available under the
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Data created while the app runs

`runtime/planner_state.db` holds saved scenarios (`saved_scenario`) and recorded shop sales
(`stock_sale`). It is created on first use, is separate from the reference data, and can be deleted to
start afresh.
