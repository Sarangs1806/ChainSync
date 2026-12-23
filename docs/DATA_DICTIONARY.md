# Data dictionary

`data/pds_network.db` is an SQLite 3 database built from the workbooks in `data/raw/`. Never edit it
by hand. Change a workbook, then run:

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

| Column | Type | Description |
|---|---|---|
| `shop_id` | text, key | Local shop code, or the ePOS number where no local code exists |
| `epos_id` | text | ePOS shop number |
| `latitude`, `longitude` | real | Degrees |
| `existing_depot_code` | text, refers to `depot` | Depot recorded in the source |
| `source_mean_demand_kg` | real | Mean demand as supplied. **Not used for planning**; see `docs/VALIDATION.md`, section 2.2 |
| `source_row` | integer | Row order in the source file |

### `monthly_demand` (11,568 rows)

| Column | Type | Description |
|---|---|---|
| `shop_id` | text, key, refers to `shop` | Shop |
| `period` | text, key | Month as `YYYY-MM`, from 2024-09 to 2025-08 |
| `demand_kg` | real | Demand in that month, kg |

### `road_distance_sample` (30 rows)

Straight-line and road distances, in km, from the Koyilandy depot to 30 of its shops.

### `source_file` (5 rows)

Name, SHA-256 checksum, row count and purpose of each source workbook.

### `data_finding`

Results of the automatic data checks: severity, title, evidence and how it was handled.

## Views

| View | Content |
|---|---|
| `v_shop_mean_demand` | Mean and peak monthly demand of each shop |
| `v_monthly_total` | Total demand of each month |

## Source workbooks

| File | Original in Phase 4 | Content |
|---|---|---|
| `depot_capacity.xlsx` | `Kozhikode depot capacity.xlsx` | Depot locations and capacities |
| `shop_static_demand.xlsx` | `Full list with demand without splitting.xlsx` | Shop locations, depot codes, supplied mean demand |
| `shop_monthly_demand.xlsx` | `Monthly demand shop.xlsx` | Demand of each shop by month |
| `shop_id_crosswalk.xlsx` | `Updated remaining coordinates.xlsx` | Local shop codes and ePOS numbers |
| `road_distance_sample.xlsx` | `Distance.xlsx` | Road distances for 30 shops |

The files are byte-for-byte copies of the originals under clearer names.

## Data created while the app runs

`runtime/planner_state.db` holds saved scenarios (`saved_scenario`) and recorded shop sales
(`stock_sale`). It is created on first use, is separate from the reference data, and can be deleted to
start afresh.
