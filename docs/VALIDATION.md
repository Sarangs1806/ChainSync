# Validation and differences from the thesis

This document records how the planner was checked, which faults were found in the earlier scripts and
data, and how each was resolved. Read it before quoting any figure from an earlier version.

## 1. The earlier results can be reproduced

`src/pds_resilience/validation.py` repeats the Phase 4 scripts rule for rule, faults included, on the
data supplied. The results agree with the Phase 4 output workbooks:

| Result | Phase 4 file | Reproduced |
|---|---:|---:|
| Nearest depot, total | 8,709.42 km | 8,709.42 km |
| Six depots with pairing, as reported | 10,033.04 km | 10,033.04 km |
| CRO South closed with pairing, as reported | 10,400.74 km | 10,400.74 km |
| Shops moved, each of 12 months | 567 in total | 567, and all 12 months agree |

The six-depot assignment also agrees shop by shop, 964 of 964. The planner therefore starts from the
same data and logic, and the differences below come from specific corrections.

## 2. Corrections

### 2.1 Paired runs were counted twice

The scripts wrote the full length of a paired run against both of its shops and then added every
shop. Counting each run once:

| Phase 4 plan | As reported | Each run counted once |
|---|---:|---:|
| Six depots | 10,033 km | 6,883 km |
| CRO South closed | 10,401 km | 7,082 km |

### 2.2 Mean demand does not match monthly demand

The supplied mean demand should equal the average of the 12 monthly values for the same shop. It does
so for none of the 964 shops. For 927 shops it equals the average of a *different* shop exactly, in
long shifted blocks, which is what happens when one column of a workbook is sorted without the others.

Example: shop 11KYD001 has a supplied mean of 8,964 kg, but its monthly values average 13,809 kg.

**Resolution.** Every mean is recalculated from the monthly records. Measured with the recalculated
mean, the Phase 4 six-depot plan loads CRO South to 114% and Thamarassery to 118% of capacity.

**Still open.** The files cannot show whether the mean column or the monthly table is the misplaced
one. Compare a few shops with the ePOS portal. If the monthly table is wrong, replace
`data/raw/shop_monthly_demand.xlsx` and run `python scripts/build_database.py`.

### 2.3 The number of new depots

The k-means script chose k = 7 as the *smallest* second difference of the distance curve. An elbow is
where the curve bends most, so the rule selected the opposite. The Kneedle rule gives 3 for k from 1
to 10. Three sites of 1,576 t cannot hold a mean demand of 6,816 t; five can. The planner recommends
5, and any number can still be selected.

| Sites | Direct distance | Delivery distance | Fullest site |
|---:|---:|---:|---:|
| 5 | 7,349 km | 5,479 km | 99.8% |
| 6 | 6,688 km | 5,067 km | 97% |
| 7 | 6,158 km | 4,646 km | 80% |

Five sites leave almost no spare capacity: the 7,715 t of January 2025 would fill 98% of all five
together. Six or more sites, or larger ones, give room for peak months.

The earlier 51% saving compared seven new sites *with* pairing against six existing depots *without*
pairing. Compare direct with direct, or delivery with delivery.

### 2.4 Depot labels

The thesis tables give 77 shops to TSO Kozhikode and 209 to CRO North. The codes in the source data
give the reverse: 209 to TKD (TSO) and 77 to CNK (CRO North).

**Resolution.** The source codes are used. Under them the existing assignment loads TKD to 143%.
If the two labels were exchanged, TKD would be at 80% and CNK at 45%, and the existing total would be
11,374 km instead of 11,346 km. CSK is at 135% either way. The optimised plans do not depend on the
labels; only comparisons with the existing assignment do.

**Still open.** Confirm the labels with the Civil Supplies office.

### 2.5 Rules that differed between scripts

| Earlier behaviour | Now |
|---|---|
| Three different penalties, including an extra penalty above 90% and a fixed bonus of 5 | One penalty function, eq. 3.23 |
| The web app planned with the following month's demand | The selected month is used |
| Some scripts allowed 110% of capacity | One capacity limit, 100% by default |
| Fixed limits of 25 km in total and 8 km extra | Optional settings, off by default |
| `code1.py` could leave a shop out when nothing fitted | Every shop is always assigned, and any overload is reported |
| k-means reported labels from one step before its final centroids | Sites are fixed first, then shops are assigned |
| Slides quote a vehicle of 11,350 kg; the code uses 12,000 kg | 12,000 kg, adjustable |

## 3. Current results

Mean monthly demand, default settings:

| Plan | Direct | Delivery | Fullest depot | Shops that change depot |
|---|---:|---:|---:|---:|
| Existing assignment | 11,346 km | 8,325 km | 143% | – |
| Nearest depot | 8,709 km | 6,330 km | 141% | 389 |
| Penalty heuristic | 9,083 km | 6,580 km | 100% | 380 |
| Exact optimum | 9,012 km | 6,606 km | 100% | 390 |

The penalty heuristic is 20% shorter than the existing assignment, within every capacity, and 0.8%
longer than the exact optimum.

CRO South (CSK) closed, measured against the penalty heuristic plan:

| Response | Direct | Change | Shops moved | Fullest depot |
|---|---:|---:|---:|---:|
| Transfer to TSO | 9,475 km | +392 km | 75 | 131% |
| Penalty re-clustering | 9,570 km | +488 km | 75 | 100% |
| Full re-optimisation | 9,418 km | +336 km | 129 | 100% |

The thesis reports that transfer is the longer option. With the corrected data it is slightly shorter
than re-clustering, but it overloads TSO, so it is not a workable plan.

Over the 12 months, re-clustering keeps every depot within capacity. On average 98.2% of shops keep
their depot (the thesis reports 97.66%). The hardest month is January 2025: 7,715 t of demand and 56
shops moved.

## 4. Thesis figures that the supplied files do not reproduce

| Quantity | Thesis | Supplied files |
|---|---:|---:|
| Existing assignment | 11,506.97 km | 11,345.60 km |
| Nearest depot | 9,026.99 km | 8,709.42 km |
| Capacity-constrained | 10,639.11 km | 10,033.04 km as reported, 6,883 km counted once |
| Seven new depots | 5,614 km | 6,156 km in the Phase 4 file |
| Shops moved in January 2025 | 8 | 76 in the Phase 4 file, 56 now |

The slides contain a third set (10,425, 8,714, 7,934, 6,439 and 5,198 km). These figures probably come
from an earlier version of the data. Before publishing, either update the thesis and slides to the
results in section 3 or supply the data version they were computed from.

## 5. Automated tests

Run `pytest`. The tests cover:

- the data: record counts, keys, checksums, findings and a rebuild of the database;
- every planning method: one depot per shop, capacity limits, closed depots, and the heuristic
  compared with the exact optimum;
- small networks whose best answer is known in advance;
- the Phase 4 reproduction in section 1;
- closures, monthly plans, siting, request parsing, stock ledger, and PDF and Excel exports;
- every page of the interface.
