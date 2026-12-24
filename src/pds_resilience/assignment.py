"""Heuristic assignment methods from the thesis.

The central idea is the penalty function of eq. 3.23, which trades distance against load:

    cost(shop, depot) = distance(shop, depot) * (1 + alpha * utilisation(depot))

A nearly full depot therefore looks further away than it is, and shops drift to depots with
spare room before the hard capacity limit is reached.
"""

from __future__ import annotations

import numpy as np

from .config import PlannerConfig
from .geo import FloatArray
from .network import BoolArray, IntArray

_TOLERANCE = 1e-9
_MIN_GAIN_KM = 1e-6


def penalised_cost(distance: FloatArray, utilisation: FloatArray, alpha: float) -> FloatArray:
    """Thesis eq. 3.23. ``utilisation`` is load over capacity, before adding the shop."""
    return distance * (1.0 + alpha * utilisation)


def depot_loads(assignment: IntArray, demand: FloatArray, n_depots: int) -> FloatArray:
    return np.bincount(assignment, weights=demand, minlength=n_depots).astype(float)


def nearest_depot(distances: FloatArray, open_mask: BoolArray) -> IntArray:
    """Assign every shop to its nearest open depot, ignoring capacity (thesis 3.4)."""
    return np.where(open_mask, distances, np.inf).argmin(axis=1).astype(np.int64)


def permitted_depots(
    distances: FloatArray, open_mask: BoolArray, config: PlannerConfig
) -> BoolArray:
    """Depots each shop may use, given closures and the optional distance limits.

    The nearest open depot is always permitted, so a distance limit can never strand a shop.
    """
    reachable = np.where(open_mask, distances, np.inf)
    nearest = reachable.min(axis=1, keepdims=True)
    allowed = np.isfinite(reachable)
    if config.max_distance_km is not None:
        allowed &= reachable <= config.max_distance_km
    if config.max_extra_km is not None:
        allowed &= reachable <= nearest + config.max_extra_km
    return allowed | (reachable <= nearest)


def assign_by_penalty(
    shops: IntArray,
    assignment: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray,
    alpha: float,
) -> IntArray:
    """Place ``shops`` one at a time at their cheapest depot (thesis 3.9.2).

    Entries of ``assignment`` equal to -1 are unassigned. Shops are placed in order of falling
    demand, because large shops are the hardest to fit once depots fill up. If no permitted depot
    has room, the shop goes to the cheapest permitted depot and the overload stays visible in the
    results: no shop is ever dropped from a plan.
    """
    result = assignment.copy()
    placed = result >= 0
    loads = depot_loads(result[placed], demand[placed], len(capacity))
    for shop in shops[np.argsort(-demand[shops], kind="stable")]:
        cost = penalised_cost(distances[shop], loads / capacity, alpha)
        cost = np.where(allowed[shop], cost, np.inf)
        fits = loads + demand[shop] <= capacity + _TOLERANCE
        depot = int(
            np.where(fits, cost, np.inf).argmin() if (fits & allowed[shop]).any() else cost.argmin()
        )
        result[shop] = depot
        loads[depot] += demand[shop]
    return result


def relieve_overloads(
    assignment: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray,
    alpha: float,
) -> IntArray:
    """Move shops out of overloaded depots until every load fits (thesis 3.5.4).

    Each step makes the single move with the smallest penalised cost increase, then updates the
    loads. A move is allowed only when the receiving depot stays within capacity, so the total
    overload falls with every step and the procedure always ends.
    """
    result = assignment.copy()
    loads = depot_loads(result, demand, len(capacity))
    while True:
        overloaded = loads > capacity + _TOLERANCE
        sources = np.flatnonzero(overloaded[result] & (demand > 0))
        if len(sources) == 0:
            return result
        cost = penalised_cost(distances[sources], loads / capacity, alpha)
        increase = cost - distances[sources, result[sources]][:, None]
        possible = (
            allowed[sources]
            & (loads[None, :] + demand[sources, None] <= capacity[None, :] + _TOLERANCE)
            & (np.arange(len(capacity))[None, :] != result[sources, None])
        )
        increase = np.where(possible, increase, np.inf)
        best = int(increase.argmin())
        row, depot = divmod(best, len(capacity))
        if not np.isfinite(increase[row, depot]):
            return result
        shop = sources[row]
        loads[result[shop]] -= demand[shop]
        loads[depot] += demand[shop]
        result[shop] = depot


def improve(
    assignment: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray,
) -> IntArray:
    """Local search: move one shop, or exchange two, while that shortens the total and still fits.

    Exchanges matter when depots are nearly full, because then hardly any single move fits.
    """
    result = assignment.copy()
    while True:
        moved = _move_shops(result, distances, demand, capacity, allowed)
        exchanged = _exchange_shops(result, distances, demand, capacity, allowed)
        if not moved and not exchanged:
            return result


def _move_shops(
    result: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray,
) -> bool:
    """Make single moves in place, best first, until none helps. Return whether any was made."""
    loads = depot_loads(result, demand, len(capacity))
    rows = np.arange(len(result))
    changed = False
    while True:
        gain = distances[rows, result][:, None] - distances
        possible = allowed & (loads[None, :] + demand[:, None] <= capacity[None, :] + _TOLERANCE)
        possible[rows, result] = False
        gain = np.where(possible, gain, -np.inf)
        shop, depot = divmod(int(gain.argmax()), len(capacity))
        if gain[shop, depot] <= _MIN_GAIN_KM:
            return changed
        loads[result[shop]] -= demand[shop]
        loads[depot] += demand[shop]
        result[shop] = depot
        changed = True


def _exchange_shops(
    result: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray,
) -> bool:
    """Exchange pairs of shops in place, best first. Return whether any exchange was made.

    One pass ranks all exchanges once and makes each one that still helps when its turn comes.
    """
    loads = depot_loads(result, demand, len(capacity))
    rows = np.arange(len(result))
    current = distances[rows, result]
    # Entry [i, j] is the distance shop i saves by going to the depot of shop j.
    saving = np.where(allowed[:, result], current[:, None] - distances[:, result], -np.inf)
    room = (capacity - loads)[result]
    change = demand[:, None] - demand[None, :]
    helps = np.triu(
        (saving + saving.T > _MIN_GAIN_KM)
        & (change <= room[None, :] + _TOLERANCE)
        & (-change <= room[:, None] + _TOLERANCE)
    )
    first, second = np.nonzero(helps)
    order = np.argsort(-(saving[first, second] + saving[second, first]), kind="stable")
    used = np.zeros(len(result), dtype=bool)
    changed = False
    for i, j in zip(first[order].tolist(), second[order].tolist(), strict=True):
        if used[i] or used[j]:
            continue
        a, b = result[i], result[j]
        extra = demand[i] - demand[j]
        if (
            loads[b] + extra > capacity[b] + _TOLERANCE
            or loads[a] - extra > capacity[a] + _TOLERANCE
        ):
            continue
        loads[a] -= extra
        loads[b] += extra
        result[i], result[j] = b, a
        used[i] = used[j] = True
        changed = True
    return changed


def minimise_penalised_total(
    assignment: IntArray,
    distances: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    usable: FloatArray,
    allowed: BoolArray,
    alpha: float,
) -> IntArray:
    """Local search on the network total of eq. 3.23.

    The objective is the sum over depots of ``distance served * (1 + alpha * utilisation)``. At
    ``alpha = 0`` it is plain distance; larger values buy a more even load with extra distance.
    ``usable`` is the hard load limit; ``capacity`` is the nominal capacity behind utilisation.
    """
    result = assignment.copy()
    n, m = distances.shape
    rows = np.arange(n)
    loads = depot_loads(result, demand, m)
    served = np.bincount(result, weights=distances[rows, result], minlength=m)

    def depot_cost(km: FloatArray, load: FloatArray, size: FloatArray) -> FloatArray:
        return km * (1.0 + alpha * load / size)

    for _ in range(20 * n):
        current = depot_cost(served, loads, capacity)
        leave = (
            depot_cost(
                served[result] - distances[rows, result], loads[result] - demand, capacity[result]
            )
            - current[result]
        )
        join = depot_cost(served + distances, loads + demand[:, None], capacity) - current
        change = leave[:, None] + join
        possible = allowed & (loads + demand[:, None] <= usable + _TOLERANCE)
        possible[rows, result] = False
        change = np.where(possible, change, np.inf)
        shop, depot = divmod(int(change.argmin()), m)
        if change[shop, depot] >= -1e-6:
            break
        origin = result[shop]
        loads[origin] -= demand[shop]
        served[origin] -= distances[shop, origin]
        loads[depot] += demand[shop]
        served[depot] += distances[shop, depot]
        result[shop] = depot
    return result
