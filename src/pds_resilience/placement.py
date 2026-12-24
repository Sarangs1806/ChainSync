"""Places the ration shops of Kozhikode city inside the area of their own office.

The shop number shows which office each shop belongs to, but no source gives the location of the 375
shops of CRO North, CRO South and TSO Kozhikode. The locations supplied for them are assumed, and
mix the three offices shop by shop. The same points are kept here and dealt out again, so that each
office covers one unbroken area. ``docs/VALIDATION.md``, section 2.4, gives the evidence.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

from .geo import FloatArray, distance_matrix
from .network import BoolArray, IntArray


def office_areas(distances: FloatArray, shop_counts: IntArray) -> IntArray:
    """Give every point to one office, at the lowest total distance to the depots.

    ``distances`` has one row per point and one column per office, and ``shop_counts`` gives the
    points each office must receive. This is the transportation problem, solved exactly with one
    column per shop.
    """
    columns = np.repeat(np.arange(len(shop_counts)), shop_counts)
    point, column = linear_sum_assignment(distances[:, columns])
    area = np.empty(len(distances), dtype=np.int64)
    area[point] = columns[column]
    return area


def place_shops(
    points: FloatArray, office: IntArray, depots: FloatArray, assumed: BoolArray
) -> IntArray:
    """Return, for each shop, the row of ``points`` where it is placed.

    Only shops with an ``assumed`` location move. Within its office's area a shop goes to the point
    that keeps the total movement lowest. The result favours the existing network: no other way of
    dealing out the points brings the shops nearer to their existing depots, by straight line.
    """
    placed = np.arange(len(points))
    pool = np.flatnonzero(assumed)
    offices, member = np.unique(office[pool], return_inverse=True)
    area = office_areas(distance_matrix(points[pool], depots[offices]), np.bincount(member))
    for index in range(len(offices)):
        shops, free = pool[member == index], pool[area == index]
        row, column = linear_sum_assignment(distance_matrix(points[shops], points[free]))
        placed[shops[row]] = free[column]
    return placed
