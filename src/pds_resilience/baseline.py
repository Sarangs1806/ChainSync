"""A modelled existing assignment for the three Kozhikode city depots.

The source places 375 shops at generated positions, so their recorded depot codes form no service
area on the map. This module gives those shops the most compact assignment that keeps the number of
shops each depot serves. It is a model, not a record. It favours the existing network: no assignment
with the same shop counts has a shorter total, so savings measured against it are cautious.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from scipy.optimize import linear_sum_assignment

from .geo import FloatArray
from .network import IntArray


def compact_assignment(
    distances: FloatArray, recorded: IntArray, shop_counts: Mapping[int, int]
) -> IntArray:
    """Reassign the shops of the depots in ``shop_counts`` at the lowest total distance.

    ``shop_counts`` gives the shops each of those depots must serve. Other shops keep their recorded
    depot. This is the transportation problem, solved exactly with one column per shop place.
    """
    places = np.repeat(list(shop_counts), list(shop_counts.values()))
    shops = np.flatnonzero(np.isin(recorded, places))
    if len(shops) != len(places):
        raise ValueError(
            f"The shop counts add up to {len(places)}, but {len(shops)} shops are recorded."
        )
    chosen, place = linear_sum_assignment(distances[np.ix_(shops, places)])
    assignment = recorded.copy()
    assignment[shops[chosen]] = places[place]
    return assignment
