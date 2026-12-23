# Method

This page describes what the planner calculates and why. Equation and section numbers such as
"eq. 3.23" refer to the thesis behind this project: Sarang S, *Optimizing Warehouse Locations for Fair
Price Shops in PDS: A Clustering Approach*, M.Tech thesis, National Institute of Technology Calicut,
May 2026. `docs/VALIDATION.md` explains where the figures here differ from the thesis.

## 1. The problem

The data covers 964 ration shops and 6 depots in Kozhikode district. Every shop must be supplied by
exactly one depot, no depot may handle more than its capacity, and the total distance should be as short as
possible. This is the *generalised assignment problem* [1].

| Symbol | Meaning |
|---|---|
| $i$, $j$ | Shop, depot |
| $d_{ij}$ | Distance from shop $i$ to depot $j$, km |
| $q_i$ | Demand of shop $i$ in the planning month, kg |
| $C_j$ | Monthly capacity of depot $j$, kg |
| $x_{ij}$ | 1 when shop $i$ is supplied by depot $j$, otherwise 0 |
| $L_j$ | Load of depot $j$: $\sum_i q_i x_{ij}$ |
| $U_j$ | Utilisation of depot $j$: $L_j / C_j$ |
| $\alpha$ | Weight of the utilisation penalty |

## 2. Distance

Straight-line distance with degrees scaled to kilometres (eqs. 3.1 to 3.3):

$$d_{ij} = \sqrt{\left(110.574\,\Delta\phi\right)^2 + \left(111.320\cos\phi_j\,\Delta\lambda\right)^2}$$

where $\phi$ is latitude and $\lambda$ is longitude, both in degrees. Two totals are reported:

- **Direct distance**: every shop is supplied by its own run, one way. This is what the planner
  minimises.
- **Delivery distance**: the same plan after nearby shops are paired on one vehicle (section 6).

## 3. The penalty function

Distance and capacity pull in opposite directions. Eq. 3.23 combines them in one cost:

$$P_{ij} = d_{ij}\,(1 + \alpha\,U_j)$$

A depot at 90% utilisation looks 1.9 times as far away as it is when $\alpha = 1$, so shops
drift towards depots with room before the hard limit is reached. Capacity itself is a separate,
strict limit: a depot may never exceed it, however low the penalised cost.

## 4. Assignment methods

**Existing assignment.** The depot recorded for each shop in the source data.

**Nearest depot.** Each shop goes to its closest depot. Capacity is ignored, so this is the shortest
total distance any plan could have.

**Penalty heuristic** (default). This is the thesis method, in three steps:

1. Start from the nearest depot.
2. While a depot is over its limit, take the shop in an overloaded depot whose move costs least,
   $\min_{i,j}\,(P_{ij} - d_{i,\text{current}})$, and move it to a depot that has room for it. Update
   the utilisations after every move.
3. Move single shops to a closer depot while that shortens the total distance and still fits.

**Exact optimum.** The same problem as an integer linear programme:

$$\min \sum_{i,j} d_{ij}x_{ij} \quad\text{subject to}\quad \sum_j x_{ij} = 1,\quad \sum_i q_i x_{ij} \le C_j,\quad x_{ij}\in\{0,1\}$$

It is solved with HiGHS [2] to within 0.1% of the proven optimum. Its purpose is to show how good the
heuristic is: on mean demand the heuristic is 0.8% longer than the optimum.

## 5. Trade-off between distance and balance

Two curves show the price of a more even network:

- **Penalty curve.** Local search on $\sum_j D_j(1+\alpha U_j)$, where $D_j$ is the distance served
  by depot $j$, for rising values of $\alpha$.
- **Efficient frontier.** The exact model is solved again under tighter ceilings on utilisation (the
  epsilon-constraint method [3]). No plan can lie below this curve.

## 6. Delivery pairing

One vehicle may supply two shops on a single depot, first shop, second shop run
(eqs. 3.8 to 3.10). Two shops can be paired when all of these hold:

- they have the same depot;
- their combined demand fits the vehicle, 12,000 kg;
- they are at most 5 km apart, and closer to each other than either is to the depot;
- pairing saves at least 2 km.

The saving is the longer depot distance minus the distance between the shops. Pairs are taken in
order of saving, largest first, as in the Clarke and Wright savings method [4]. Each paired run is
counted once.

## 7. Where depots should be

New sites are found with k-means [5, 6] under a capacity limit, known as constrained k-means [7]:

1. Ordinary k-means with ten k-means++ starts gives the first centroids.
2. Shops are assigned to centroids so that total squared distance is lowest and no site exceeds
   its capacity. This step uses the exact solver.
3. Each centroid moves to the mean position of its shops. Steps 2 and 3 repeat until the total
   stops falling.
4. With the sites fixed, a final assignment minimises plain distance.

Shops count equally by default. An option weights them by demand instead.

**How many sites.** Two rules are combined and the larger answer is recommended:

- the elbow of the distance curve by the Kneedle rule [8], tested for 1 to 10 sites;
- the fewest sites that can hold the demand: total demand divided by site capacity, rounded up.

For this network the elbow is 3 and capacity needs 5, so 5 is recommended. The silhouette score [9]
is shown as supporting evidence.

A centroid is a mathematical point. It may fall on a river or a hillside, so treat it as a search
area for a real site.

## 8. Depot closures

Three responses are compared with the baseline plan, using the same month of demand:

| Response | Shops of the closed depot | Other shops |
|---|---|---|
| Transfer to one depot | All go to one chosen depot, whatever its capacity | Stay |
| Penalty re-clustering | Largest demand first, each to its cheapest depot with room by $P_{ij}$ | Move only to relieve an overload |
| Full re-optimisation | Reassigned by the exact model | May all move |

If no plan fits, the result says which depots are over capacity. A shop is never dropped.

## 9. Monthly demand

Each month starts again from the same baseline plan and moves shops only where that month's demand
overloads a depot. Pairs that are still feasible are kept, so delivery schedules change as little as
possible. Stability (eq. 3.24) is the share of shops that keep their depot:

$$S = 1 - \frac{\text{shops that change depot}}{\text{all shops}}$$

## 10. Default settings and where they come from

| Setting | Default | Source |
|---|---|---|
| Penalty weight $\alpha$ | 1.0 | Eq. 3.23 |
| Depot capacity limit | 100% of nominal | Thesis capacity constraint |
| Vehicle capacity | 12,000 kg | Phase 4 scripts (the slides say 11,350 kg) |
| Longest distance between paired shops | 5 km | Phase 4 scripts |
| Smallest pairing saving | 2 km | Phase 4 scripts |
| Capacity of a new site | 1,576,000 kg | Phase 4 k-means script; equal to Thamarassery today |
| Limits on distance to depot and on extra distance | Off | Used by the earlier web app (25 km and 8 km); optional here |

The sidebar changes most of these for the current session, and the Depot sites page has its own
setting for the capacity of a new site. The defaults are in `src/pds_resilience/config.py`.

## 11. Limits of the model

- Distances are straight lines. In a sample of 30 Koyilandy shops, roads were 1.40 times as long. The
  ratio elsewhere in the district is not known.
- Distance is measured per run, not per tonne. A shop that needs two vehicle loads counts once.
- Capacity is treated as monthly throughput. Stock carried between months is not modelled.
- Demand is recorded demand from September 2024 to August 2025, not a forecast.
- Road closures, vehicle numbers, driver hours, costs and contracts are outside the model.

Use the results to compare options. Confirm them on the ground before changing a supply order.

## References

1. Ross, G. T. and Soland, R. M. (1975). A branch and bound algorithm for the generalized assignment
   problem. *Mathematical Programming*, 8, 91–103.
2. Huangfu, Q. and Hall, J. A. J. (2018). Parallelizing the dual revised simplex method.
   *Mathematical Programming Computation*, 10, 119–142.
3. Haimes, Y. Y., Lasdon, L. S. and Wismer, D. A. (1971). On a bicriterion formulation of the problems
   of integrated system identification and system optimization. *IEEE Transactions on Systems, Man,
   and Cybernetics*, 1(3), 296–297.
4. Clarke, G. and Wright, J. W. (1964). Scheduling of vehicles from a central depot to a number of
   delivery points. *Operations Research*, 12(4), 568–581.
5. Lloyd, S. P. (1982). Least squares quantization in PCM. *IEEE Transactions on Information Theory*,
   28(2), 129–137.
6. Arthur, D. and Vassilvitskii, S. (2007). k-means++: the advantages of careful seeding. *Proceedings
   of the 18th ACM-SIAM Symposium on Discrete Algorithms*, 1027–1035.
7. Bradley, P. S., Bennett, K. P. and Demiriz, A. (2000). Constrained k-means clustering. Microsoft
   Research Technical Report MSR-TR-2000-65.
8. Satopää, V., Albrecht, J., Irwin, D. and Raghavan, B. (2011). Finding a "kneedle" in a haystack:
   detecting knee points in system behavior. *31st International Conference on Distributed Computing
   Systems Workshops*, 166–171.
9. Rousseeuw, P. J. (1987). Silhouettes: a graphical aid to the interpretation and validation of
   cluster analysis. *Journal of Computational and Applied Mathematics*, 20, 53–65.
