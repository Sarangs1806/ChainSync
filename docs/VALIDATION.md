# Validation and differences from the thesis

This document records how the planner was checked, which faults were found in the earlier scripts and
data, and how each was resolved. Read it before quoting any figure from an earlier version.

## 1. The earlier results can be reproduced

`src/pds_resilience/validation.py` repeats the Phase 4 scripts rule for rule, faults included, on the
data supplied, with straight-line distance as in the thesis. The results agree with the Phase 4 output
workbooks:

| Result | Phase 4 file | Reproduced |
|---|---:|---:|
| Nearest depot, total | 8,709.42 km | 8,709.42 km |
| Six depots with pairing, as reported | 10,033.04 km | 10,033.04 km |
| CRO South closed with pairing, as reported | 10,400.74 km | 10,400.74 km |
| Shops moved, each of 12 months | 567 in total | 567, and all 12 months agree |

The six-depot assignment also agrees shop by shop, 964 of 964. The planner therefore starts from the
same data and logic, and the differences below come from specific corrections.

## 2. Corrections

The figures in this section use straight-line distance, so that they can be compared with the thesis.

### 2.1 Paired runs were counted twice

The scripts wrote the full length of a paired run against both of its shops and then added every
shop. Counting each run once:

| Phase 4 plan | As reported | Each run counted once |
|---|---:|---:|
| Six depots | 10,033 km | 6,883 km |
| CRO South closed | 10,401 km | 7,082 km |

### 2.2 Monthly demand was filed under the wrong shops

The supplied mean demand should equal the average of the 12 monthly values beside the same shop. It
does so for none of the 964 shops. For 927 shops it equals the average of the records beside a
*different* shop exactly, in long unbroken blocks. Example: the mean of 11KYD001, 8,964 kg, belongs to
the records that stand beside 2159332. The records beside 11KYD001 average 13,809 kg.

One of the two columns had moved. The records themselves show which. Shops of one office share a
seasonal pattern, because their stock is released together, so correctly filed records should change
pattern where the shop codes change office.

| Position of the monthly records | Shifts that fit the offices at least as well |
|---|---:|
| As filed in the workbook | 43% (no better than chance) |
| Moved beside their own mean | 0.1% |

Once the records are moved, two of the strongest breaks in the monthly table fall within one row of the
first CNK shop and the first TKD shop.

**Resolution.** The mean column is taken as correct and the records are moved to it
(`src/pds_resilience/alignment.py`):

- 927 shops are recognised by their mean.
- 14 shops have a mean that was edited by hand, 9 of them by a round 1,000 to 2,100 kg. Their records
  are recognised by position, between two recognised neighbours, and the mean is recalculated.
- 23 Thamarassery shops, 11TMY100 to 11TMY122, have a mean but no records that lead to it. Their mean
  is spread over the months in the proportions of the other Thamarassery shops. Their monthly figures
  are estimates.
- The records left over, 23 rows, are not used.

The workbook in `data/raw` is unchanged. The database keeps both versions side by side.

**Still open.** This is strong evidence, not proof. Compare a few shops with the ePOS portal: for
11KYD001, September 2024 to August 2025 should average 8,964 kg, not 13,809 kg.

Versions 1.0 and 1.1 did the opposite: they trusted the position of the monthly records and
recalculated the mean. Their results differ slightly for that reason.

### 2.3 The number of new depots

The k-means script chose k = 7 as the *smallest* second difference of the distance curve. An elbow is
where the curve bends most, so the rule selected the opposite. The Kneedle rule gives 3 for k from 1
to 10. Three sites of 1,576 t cannot hold a mean demand of 6,864 t; five can. The planner recommends
5, and any number can still be selected.

| Sites | Direct distance | Delivery distance | Fullest site |
|---:|---:|---:|---:|
| 5 | 7,387 km | 5,529 km | 99% |
| 6 | 6,688 km | 5,090 km | 93% |
| 7 | 6,158 km | 4,724 km | 92% |

Five sites leave almost no spare capacity: the 7,772 t of January 2025 would fill 99% of all five
together. Six or more sites, or larger ones, give room for peak months.

The earlier 51% saving compared seven new sites *with* pairing against six existing depots *without*
pairing. Compare direct with direct, or delivery with delivery.

### 2.4 The existing assignment of the city shops

On a map, the recorded codes of CRO North (CNK), CRO South (CSK) and TSO Kozhikode (TKD) are mixed shop
by shop. The codes are not the cause. The *locations* of these 375 shops look generated:

| Check | 375 city shops | 589 other shops |
|---|---:|---:|
| Closest two shops | 0.50 km apart | same point |
| Shops with a neighbour closer than 0.49 km | 0% | 37% |
| Decimals in the coordinates | up to 15 | mostly 6 or 7 |
| Of the five nearest shops, share with the same depot | 34% | 95% |

In a city, ration shops stand closer together than elsewhere, not evenly 0.5 km or more apart. Ten of
the 11 shops recorded in water are among these 375. The thesis was also computed from other locations
for these shops: its table 5.1 agrees with the supplied files to within 0.1% for Koyilandy, Vadakara and
Thamarassery, but differs by 18% to 27% for the three city depots.

No file holds the true locations, so the recorded assignment cannot be drawn correctly.

**Resolution.** The existing assignment of these 375 shops is **modelled**, and is labelled "Existing
(modelled)" in the app and the exports. The rule is in `src/pds_resilience/baseline.py`:

> Keep the number of shops each city depot serves, and give each depot its shops so that the total
> distance is as short as possible.

- The rule was not tuned to the savings. It favours the existing network: it is the shortest assignment
  with those counts, so the savings reported against it are cautious.
- Distance is measured by straight line here, because that gives each depot one unbroken area. By road
  the result is 13,585 km, 11 km (0.1%) above the shortest possible with the same counts. The saving is
  13% either way.
- The counts are those of thesis table 5.1: CNK 209, CSK 89, TKD 77. The source codes have CNK and TKD
  the other way round. Under the source codes TKD would run at 159% of its capacity every month and CNK
  at 17%. Under the thesis counts all six depots fit. The choice changes the existing total by
  less than 0.1%.
- The other 589 shops keep their recorded depot.
- The codes as supplied stay available as "Recorded codes".

**Still open.** Two things are needed from the Civil Supplies office: surveyed coordinates for the 375
city shops, and the list of shops each depot serves. Until then every distance for these shops,
in every plan, is provisional.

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

## 3. Road distances

### 3.1 Check against measured distances

The project data includes road distances measured for 30 Koyilandy shops. They were not used to build
the road model, so they are an independent check.

| | Road model against measured |
|---|---:|
| Total for 30 shops | 97.8% |
| Typical difference for one shop | 3% |
| Largest difference for one shop | 16% |

The model finds the shortest drive, while a map service usually suggests the fastest, which may explain
the slightly lower total. The sample covers one taluk only. A similar sample from Thamarassery or
Vadakara would show whether the agreement holds in the hills.

### 3.2 Shops with doubtful locations

- **11 shops are recorded inside a river, lake or backwater:** 11KYD225, 2157004, 2157113, 2158141,
  2159098, 2159115, 2159245, 2159254, 2159261, 2159330 and 2159351.
- **28 more are on land but over 200 m from a mapped road.** The furthest is 2158153, at 772 m.

Each is measured from the nearest road that connects to the network, plus the straight gap. The source
coordinates were not changed. The app lists all 39 with map links under Data and checks, Shop
locations. Correct them in `data/raw/shop_static_demand.xlsx`, then rebuild as the README describes.

### 3.3 Effect on the plan

Measuring by road changes the depot of 74 of the 964 shops in the penalty heuristic plan. On average a
shop is 1.30 times as far from its nearest depot by road as by straight line.

## 4. Current results

Mean monthly demand, default settings, **by road**:

| Plan | Direct | Delivery | Fullest depot | Shops that change depot |
|---|---:|---:|---:|---:|
| Existing (modelled) | 13,585 km | 10,082 km | 95% | – |
| Recorded codes, as supplied | 14,322 km | 10,902 km | 159% | – |
| Nearest depot | 11,342 km | 8,495 km | 137% | 289 |
| Penalty heuristic | 11,777 km | 8,779 km | 100% | 243 |
| Exact optimum | 11,659 km | 8,851 km | 100% | 267 |

The penalty heuristic is 13% shorter than the modelled existing assignment, within every capacity, and
1.0% longer than the exact optimum. It gains distance by filling Vadakara and Thamarassery, which leaves
them no spare capacity in an average month. Quote the 13% together with the word "modelled". Against
the recorded codes the figure would be 18%, but that total rests on locations that look generated.

The same plans **by straight line**, for comparison with the thesis:

| Plan | Direct | Delivery | Fullest depot | Shops that change depot |
|---|---:|---:|---:|---:|
| Existing (modelled) | 10,672 km | 7,605 km | 95% | – |
| Recorded codes, as supplied | 11,346 km | 8,202 km | 159% | – |
| Nearest depot | 8,709 km | 6,316 km | 135% | 290 |
| Penalty heuristic | 9,053 km | 6,565 km | 100% | 263 |
| Exact optimum | 8,953 km | 6,552 km | 100% | 278 |

CRO South (CSK) closed, measured against the penalty heuristic plan:

| Response | Road | Change | Shops moved | Fullest depot | Straight line | Change |
|---|---:|---:|---:|---:|---:|---:|
| Transfer to TSO | 12,178 km | +401 km | 70 | 114% | 9,463 km | +409 km |
| Penalty re-clustering | 12,275 km | +498 km | 70 | 100% | 9,547 km | +494 km |
| Full re-optimisation | 12,061 km | +284 km | 127 | 100% | 9,359 km | +306 km |

The thesis reports that transfer is the longer option. With the corrected data it is slightly shorter
than re-clustering, but it overloads TSO, so it is not a workable plan.

New depot sites of 1,576 t:

| Sites | Road, direct | Road, delivery | Fullest site | Straight line, direct |
|---:|---:|---:|---:|---:|
| 5 | 9,659 km | 7,402 km | 99.7% | 7,387 km |
| 6 | 8,648 km | 6,689 km | 100% | 6,688 km |
| 7 | 7,974 km | 6,168 km | 77% | 6,158 km |

Over the 12 months, re-clustering keeps every depot within capacity. By road, 97.7% of shops keep their
depot on average (97.4% by straight line; the thesis reports 97.66%). The hardest month is January
2025: 7,772 t of demand and 69 shops moved.

## 5. Thesis figures that the supplied files do not reproduce

| Quantity | Thesis | Supplied files |
|---|---:|---:|
| Existing assignment, recorded codes | 11,506.97 km | 11,345.60 km |
| Nearest depot | 9,026.99 km | 8,709.42 km |
| Capacity-constrained | 10,639.11 km | 10,033.04 km as reported, 6,883 km counted once |
| Seven new depots | 5,614 km | 6,156 km in the Phase 4 file |
| Shops moved in January 2025 | 8 | 76 in the Phase 4 file, 84 now |

The slides contain a third set (10,425, 8,714, 7,934, 6,439 and 5,198 km). These figures probably come
from an earlier version of the data. Before publishing, either update the thesis and slides to the
results in section 4 or supply the data version they were computed from.

## 6. Automated tests

Run `pytest`. The tests cover:

- the data: record counts, keys, checksums, findings and a rebuild of the database;
- every planning method: one depot per shop, capacity limits, closed depots, and the heuristic
  compared with the exact optimum;
- small networks whose best answer is known in advance;
- the Phase 4 reproduction in section 1;
- the demand realignment and the modelled existing assignment, on the real data and on small cases;
- road distances: the measured sample, the doubtful locations, and routing on a small invented map with
  a one-way road, a footpath, an isolated road and a pond;
- closures, monthly plans, siting, request parsing, stock ledger, and PDF and Excel exports;
- every page of the interface.
