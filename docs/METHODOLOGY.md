# Method

This page describes what the planner calculates and why. Equation and section numbers such as
"eq. 3.23" refer to the thesis behind this project: Sarang S, *Optimizing Warehouse Locations for Fair
Price Shops in PDS: A Clustering Approach*, M.Tech thesis, National Institute of Technology Calicut,
May 2026. `docs/VALIDATION.md` explains where the figures here differ from the thesis.

## 1. The problem

The data covers the 942 open ration shops of the project's shop list and 6 depots in Kozhikode district. Every shop must be supplied by
exactly one depot, no depot may handle more than its capacity, and the total distance should be as
short as possible. This is the *generalised assignment problem* [1].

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

Every method uses the same distance, chosen in the sidebar.

**Road distance** (default). The shortest drive for a lorry, in five steps:

1. Road lines for the district come from Overture Maps [10], which are mostly OpenStreetMap. Footpaths,
   steps, farm tracks, roads under construction and roads closed to lorries are left out. One-way roads
   are respected.
2. Only the main connected network is used, so no shop is joined to an isolated piece of road.
3. Each depot and shop is joined to the nearest point on that network.
4. Dijkstra's algorithm [11] finds the shortest drive between every pair of joining points.
5. The straight gap at each end is added:

$$d_{ij} = g_i + r_{ij} + g_j$$

where $r_{ij}$ is the drive and $g$ is the gap between a location and the road. Half of all gaps are
below 17 m. A shop recorded in an isolated place or in water is therefore measured from the nearest
reachable road, and its long gap is visible. These shops are listed under Data and checks, Shop
locations.

**Straight-line distance**, as in the thesis. Degrees are scaled to kilometres (eqs. 3.1 to 3.3):

$$d_{ij} = \sqrt{\left(110.574\,\Delta\phi\right)^2 + \left(111.320\cos\phi_j\,\Delta\lambda\right)^2}$$

where $\phi$ is latitude and $\lambda$ is longitude, both in degrees.

Two totals are reported:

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

**Existing assignment.** Every shop at the depot of the supply office that ePOS gives for it [15]. No
source gives the locations of the shops of CRO North, CRO South and TSO Kozhikode, so these are
assumed: the supplied points are dealt out so that each office covers one unbroken area. With $n_j$ the
number of shops of office $j$,

$$\min \sum_{i,j} d_{ij}x_{ij} \quad\text{subject to}\quad \sum_j x_{ij} = 1,\quad \sum_i x_{ij} = n_j,\quad x_{ij}\in\{0,1\}$$

where $i$ is a point and $d$ is the straight-line distance. This is the transportation problem, solved
exactly [13]. It puts the shops as near to their existing depots as the points allow, so a saving measured
against it is a cautious one. `docs/VALIDATION.md`, section 2.4, gives the evidence.

**Nearest depot.** Each shop goes to its closest depot. Capacity is ignored, so this is the shortest
total distance any plan could have.

**Penalty heuristic** (default). This is the thesis method, in three steps:

1. Start from the nearest depot.
2. While a depot is over its limit, take the shop in an overloaded depot whose move costs least,
   $\min_{i,j}\,(P_{ij} - d_{i,\text{current}})$, and move it to a depot that has room for it. Update
   the utilisations after every move.
3. Move single shops to a closer depot, or exchange two shops between their depots, while that
   shortens the total distance and still fits. Exchanges matter here because the depots are nearly full,
   so few single moves fit. Both are standard local search moves for this problem [14].

**Exact optimum.** The same problem as an integer linear programme:

$$\min \sum_{i,j} d_{ij}x_{ij} \quad\text{subject to}\quad \sum_j x_{ij} = 1,\quad \sum_i q_i x_{ij} \le C_j,\quad x_{ij}\in\{0,1\}$$

It is solved with HiGHS [2] to within 0.1% of the proven optimum. Its purpose is to show how good the
heuristic is: on mean demand the heuristic is 1.3% longer than the
optimum.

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

Shops are grouped under a capacity limit, and each site is put at the centre of its group. Both
versions repeat two steps until the total stops falling: assign the shops, then move the centres. The
assignment uses the exact solver, so no site exceeds its capacity.

**By road** (default). A k-means centroid is an average position. It has no road distance and may lie in
a river. The centre is therefore the *median*: the point on the road in front of one of the shops from
which the total drive to the group is shortest.

1. Ordinary k-means [5, 6] gives the first centroids. Each one moves to the nearest road point.
2. Sites are swapped one at a time for a better point until no swap shortens the total drive. This is
   the vertex substitution method of Teitz and Bart [12] for the p-median problem.
3. Shops are assigned under capacity, and each site moves to the median of its shops. This repeats
   until the total stops falling.

**By straight line**, as in the thesis. This is constrained k-means [7]:

1. Ordinary k-means with ten k-means++ starts gives the first centroids.
2. Shops are assigned so that total squared distance is lowest under capacity.
3. Each centroid moves to the mean position of its shops. Steps 2 and 3 repeat.

In both, a final assignment minimises plain distance with the sites fixed. Shops count equally by
default. An option weights them by demand instead.

**How many sites.** Two rules are combined and the larger answer is recommended:

- the elbow of the distance curve by the Kneedle rule [8], tested for 1 to 10 sites;
- the fewest sites that can hold the demand: total demand divided by site capacity, rounded up.

For this network the elbow is 3 and capacity needs 6, so 6 is recommended, by road and by straight
line. The silhouette score [9] is calculated as supporting evidence.

A proposed site is a search area, not a plot of land.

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
| Distance | Road | Overture Maps; the thesis uses straight lines |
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

- Road distance is the shortest drive on the mapped roads. It ignores travel time, traffic, turn
  restrictions, and road width or weight limits that are not on the map. For 30 Koyilandy shops with a
  measured road distance, the total is 2% shorter than measured, and single shops differ by up to 16%.
- The locations of the city shops are assumed, so every distance for them is provisional.
- A shop with wrong coordinates has a wrong distance. If it is recorded in a river, the nearest road may
  be on the wrong bank.
- Distance is measured per run, not per tonne. A shop that needs two vehicle loads counts once.
- Capacity is treated as monthly throughput. Stock carried between months is not modelled. The supplied
  capacities are below the demand of two months, so they need to be confirmed.
- Demand is the rice and wheat that each shop issued from September 2024 to August 2025 according to
  ePOS [15], not a forecast. Atta, sugar and kerosene are not counted. 22 listed shops issued nothing and
  are left out, and so are the ePOS shops without a known location (`docs/VALIDATION.md`, 2.2).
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
10. Overture Maps Foundation (2026). *Transportation* and *Base* themes, release 2026-12-16.0.
    Includes data © OpenStreetMap contributors, Open Database License.
11. Dijkstra, E. W. (1959). A note on two problems in connexion with graphs. *Numerische Mathematik*,
    1, 269–271.
12. Teitz, M. B. and Bart, P. (1968). Heuristic methods for estimating the generalized vertex median of
    a weighted graph. *Operations Research*, 16(5), 955–961.
13. Crouse, D. F. (2016). On implementing 2D rectangular assignment algorithms. *IEEE Transactions on
    Aerospace and Electronic Systems*, 52(4), 1679–1696.
14. Osman, I. H. (1995). Heuristics for the generalised assignment problem: simulated annealing and tabu
    search approaches. *OR Spektrum*, 17, 211–225.
15. Food, Civil Supplies and Consumer Affairs Department, Government of Kerala. *AePDS Kerala*, offtake
    report. <https://epos.kerala.gov.in/Offtake_Report.jsp>, read on 24 December 2026.
