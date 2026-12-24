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
same logic, and the differences below come from specific corrections.

## 2. Corrections

The figures in this section use straight-line distance, so that they can be compared with the thesis.

### 2.1 Paired runs were counted twice

The scripts wrote the full length of a paired run against both of its shops and then added every
shop. Counting each run once:

| Phase 4 plan | As reported | Each run counted once |
|---|---:|---:|
| Six depots | 10,033 km | 6,883 km |
| CRO South closed | 10,401 km | 7,082 km |

### 2.2 The earlier demand figures do not match the ePOS portal

The thesis names the ePOS portal (AePDS Kerala) as the source of demand. Its public offtake report [A]
gives the stock issued by every shop in every month. For the open shops, September 2024 to August 2025:

| Compared with the quantity issued on ePOS | Correlation |
|---|---:|
| Monthly figures in the earlier workbook, as filed | -0.05 |
| Separate mean demand column in the earlier workbook | 0.02 |
| ePOS itself, first month against last month | 0.98 |

A shop that is large in one month is large in the others, so real figures for the same shops would agree
closely. The earlier figures do not. Four months were also searched for the same figures under other
shops, for several card categories. No record agreed with any shop in the right months.

Version 1.2 moved the earlier records between shops until they agreed with the supplied means. That made
the workbooks agree with each other, but ePOS does not support the result, so the step has been removed.

**Resolution.** Demand is now the rice and wheat issued by each shop according to ePOS, over all card
categories. Atta, sugar and kerosene are not counted.

| | Earlier workbook | ePOS |
|---|---:|---:|
| Average month, shops in the list | 6,864 t (supplied means) | 9,260 t |
| 11KYD001, monthly average | 8,964 kg or 13,809 kg | 15,809 kg |

- 22 listed shops issued nothing in any month. They are treated as closed and left out, so plans cover 942
  shops.
- 17 shops on ePOS are not in the shop list. They issued 1.2% of the district total. Their locations are not
  known, so they are left out.
- Over the year the shops received 5% more than they issued. Deliveries swing from month to month, so
  the quantity issued is used.

The figures are in `data/raw/epos_monthly_demand.csv`. `scripts/fetch_epos_demand.py` downloads them again.
The earlier workbooks are kept only to reproduce the results in section 1.

**Consequence.** An average month fills 95% of the capacity of all six depots together. Demand in September
2024 (10,111 t) and August 2025 (11,139 t) is above their combined 9,731 t, so no assignment can fit those
months. Confirm with Supplyco whether the supplied capacities are storage at one time or throughput per
month. A godown that is filled more than once a month can supply more than its storage.

[A] Food, Civil Supplies and Consumer Affairs Department, Government of Kerala. *AePDS Kerala*, offtake
report. <https://epos.kerala.gov.in/Offtake_Report.jsp>, read on 24 December 2026.

### 2.3 The number of new depots

The k-means script chose k = 7 as the *smallest* second difference of the distance curve. An elbow is
where the curve bends most, so the rule selected the opposite. The Kneedle rule gives 3 for k from 1
to 10. Capacity needs more: the average demand of 9,260 t fills 5.9 sites of 1,576 t. The planner recommends
6, and any number can still be selected.

| Sites | Direct distance | Delivery distance | Fullest site |
|---:|---:|---:|---:|
| 6 | 6,623 km | 5,998 km | 100% |
| 7 | 6,044 km | 5,470 km | 100% |
| 8 | 5,524 km | 5,064 km | 99.5% |

Six sites hold 9,456 t, which leaves almost no room above an average month. The 11,139 t of August 2025
needs eight.

The earlier 51% saving compared seven new sites *with* pairing against six existing depots *without*
pairing. Compare direct with direct, or delivery with delivery.

### 2.4 The shops of the three Kozhikode city offices

**Which office a shop belongs to is confirmed.** ePOS lists every shop under a supply office [A]. All 964
shops are listed under the office used here:

| Office | ePOS code | Shop numbers | Shops in the list | Open shops |
|---|---:|---|---:|---:|
| CRO North (CNK) | 57 | 2157… | 77 | 72 |
| CRO South (CSK) | 58 | 2158… | 89 | 85 |
| TSO Kozhikode (TKD) | 59 | 2159… | 209 | 200 |
| Koyilandy (KYD) | 60 | 2160… | 253 | 250 |
| Vadakara (VDK) | 61 | 2161… | 214 | 213 |
| Thamarassery (TSY) | 78 | 2178… | 122 | 122 |

Each shop's existing depot is the depot of its office. The thesis tables 5.1 and 5.2 give 209 shops to CRO
North and 77 to TSO Kozhikode. The two names are exchanged there.

**Where the shops of these three offices stand is assumed.** No public source was found that gives their
locations, ePOS included, and the supplied points do not look surveyed: no two are closer than 0.50 km, although 37% of
the other shops have a nearer neighbour, and the points have no link with the office. That is why the
three depots looked mixed shop by shop on the map.

**Resolution.** The supplied points are kept, but they are dealt out again so that each office covers one
unbroken area (`src/pds_resilience/placement.py`):

1. Each office receives as many points as it has shops, at the lowest total straight-line distance to
   its depot.
2. Within its area, each shop goes to the point that keeps the total movement lowest.

The rule was not tuned to the savings. It favours the existing network, because no other way of dealing
out the points brings the shops nearer to their existing depots. The shops of Koyilandy, Vadakara and
Thamarassery are not touched. The workbooks in `data/raw` are unchanged.

**Consequence.** With the ePOS demand, TSO Kozhikode runs at 255% of the capacity given for the Vellayil
godown, CRO South at 145%, Koyilandy at 115% and Vadakara at 105%, while CRO North uses 24% of West Hill.
Confirm the capacities with Supplyco: West Hill may also serve TSO shops.

**Still open.** Every distance for the city shops, 357 of them open, is provisional until surveyed coordinates are
available. Data and checks, Shop locations, has a list to fill in. Enter the coordinates in
`data/raw/shop_static_demand.xlsx`, remove the office from `ASSUMED_LOCATION_OFFICES` in `config.py`, and
rebuild as the README describes.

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

Besides the 375 assumed locations, four supplied locations need checking:

- 11KYD225 is recorded inside a body of water.
- Three shops on land are over 200 m from a mapped road.

Each is measured from the nearest road that connects to the network, plus the straight gap. The app
lists them with map links under Data and checks, Shop locations. Correct them in
`data/raw/shop_static_demand.xlsx`, then rebuild as the README describes.

### 3.3 Effect on the plan

Measuring by road changes the depot of 77 of the 942 open shops in the penalty heuristic plan. On average a
shop is 1.30 times as far from its nearest depot by road as by straight line.

## 4. Current results

Mean monthly demand from ePOS, 942 open shops, default settings, **by road**:

| Plan | Direct | Delivery | Fullest depot | Shops that change depot |
|---|---:|---:|---:|---:|
| Existing assignment | 13,256 km | 12,084 km | 255% | – |
| Nearest depot | 11,120 km | 10,167 km | 193% | 283 |
| Penalty heuristic | 12,578 km | 11,565 km | 100% | 276 |
| Exact optimum | 12,416 km | 11,415 km | 100% | 278 |

The penalty heuristic is 5% shorter than the existing assignment and removes every overload. It is 1.3%
longer than the exact optimum. The larger gain is in capacity: the existing assignment puts 255% of its
stated capacity on TSO Kozhikode. The saving in distance is small because demand fills 95% of all capacity, so
many shops cannot use their nearest depot. When quoting these figures, say that the locations of the city
shops are assumed.

The same plans **by straight line**, for comparison with the thesis:

| Plan | Direct | Delivery | Fullest depot | Shops that change depot |
|---|---:|---:|---:|---:|
| Existing assignment | 10,409 km | 9,359 km | 255% | – |
| Nearest depot | 8,542 km | 7,648 km | 189% | 280 |
| Penalty heuristic | 9,890 km | 8,934 km | 100% | 275 |
| Exact optimum | 9,757 km | 8,858 km | 100% | 275 |

**CRO South (CSK) closed.** The other five depots hold 9,190 t. In an average month (9,260 t) no plan fits, and
penalty re-clustering leaves TSO at 108%. A closure fits in 9 of the 12 months, all but September 2024,
February 2025 and August 2025. October 2024, against the penalty heuristic plan:

| Response | Road | Change | Shops moved | Fullest depot | Straight line | Change |
|---|---:|---:|---:|---:|---:|---:|
| Transfer to TSO | 12,956 km | +378 km | 57 | 148% | 10,255 km | +365 km |
| Penalty re-clustering | 13,024 km | +446 km | 57 | 100% | 10,243 km | +352 km |
| Full re-optimisation | 12,292 km | -286 km | 180 | 100% | 9,621 km | -269 km |

Re-optimisation is shorter than the plan with six depots because October is a light month, and it may move
every shop. The closure of any other depot does not fit in an average month.

New depot sites of 1,576 t:

| Sites | Road, direct | Road, delivery | Fullest site | Straight line, direct |
|---:|---:|---:|---:|---:|
| 6 | 8,706 km | 8,084 km | 100% | 6,623 km |
| 7 | 7,921 km | 7,361 km | 100% | 6,044 km |
| 8 | 7,280 km | 6,766 km | 99.8% | 5,524 km |

**Over the 12 months**, the plan fits in 10. It does not fit in September 2024 and August 2025, when demand is
above the capacity of all depots together. In the other months at most 2 shops have to move by road, and 4 by
straight line.

## 5. Thesis figures that the supplied files do not reproduce

| Quantity | Thesis | Supplied files |
|---|---:|---:|
| Existing assignment, at the supplied locations | 11,506.97 km | 11,345.60 km |
| Nearest depot | 9,026.99 km | 8,709.42 km |
| Capacity-constrained | 10,639.11 km | 10,033.04 km as reported, 6,883 km counted once |
| Seven new depots | 5,614 km | 6,156 km in the Phase 4 file |
| Shops moved in January 2025 | 8 | 76 in the Phase 4 file |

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
- reading the ePOS report, and the placing of the city shops, on the real data and on small cases;
- road distances: the measured sample, the doubtful locations, and routing on a small invented map with
  a one-way road, a footpath, an isolated road and a pond;
- closures, monthly plans, siting, request parsing, stock ledger, and PDF and Excel exports;
- every page of the interface.
