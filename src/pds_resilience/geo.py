"""Scaled Euclidean distances (thesis eqs. 3.1 to 3.3) and a planar projection."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from .config import KM_PER_DEGREE_LATITUDE, KM_PER_DEGREE_LONGITUDE_AT_EQUATOR

FloatArray = NDArray[np.float64]


def distance_matrix(origins: FloatArray, destinations: FloatArray) -> FloatArray:
    """Return kilometres from every origin to every destination.

    Both arrays hold ``(latitude, longitude)`` rows in degrees. As in the thesis, the
    longitude scale is taken at the latitude of the destination.
    """
    d_lat = (origins[:, None, 0] - destinations[None, :, 0]) * KM_PER_DEGREE_LATITUDE
    scale = KM_PER_DEGREE_LONGITUDE_AT_EQUATOR * np.cos(np.radians(destinations[None, :, 0]))
    d_lon = (origins[:, None, 1] - destinations[None, :, 1]) * scale
    return np.hypot(d_lat, d_lon)


def row_distance(origins: FloatArray, destinations: FloatArray) -> FloatArray:
    """Return kilometres between matching rows, scaled as in :func:`distance_matrix`."""
    scale = KM_PER_DEGREE_LONGITUDE_AT_EQUATOR * np.cos(np.radians(destinations[:, 0]))
    return np.hypot(
        (origins[:, 0] - destinations[:, 0]) * KM_PER_DEGREE_LATITUDE,
        (origins[:, 1] - destinations[:, 1]) * scale,
    )


def to_plane(coordinates: FloatArray, reference_latitude: float) -> FloatArray:
    """Project ``(latitude, longitude)`` rows to ``(x, y)`` kilometres."""
    scale = KM_PER_DEGREE_LONGITUDE_AT_EQUATOR * np.cos(np.radians(reference_latitude))
    return np.column_stack((coordinates[:, 1] * scale, coordinates[:, 0] * KM_PER_DEGREE_LATITUDE))


def from_plane(points: FloatArray, reference_latitude: float) -> FloatArray:
    """Invert :func:`to_plane`."""
    scale = KM_PER_DEGREE_LONGITUDE_AT_EQUATOR * np.cos(np.radians(reference_latitude))
    return np.column_stack((points[:, 1] / KM_PER_DEGREE_LATITUDE, points[:, 0] / scale))
