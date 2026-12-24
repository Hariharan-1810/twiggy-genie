"""How long a delivery takes: cooking time plus travel time."""

from math import asin, ceil, cos, radians, sin, sqrt

SPEED_KM_PER_HOUR = 20  # a scooter in city traffic
EARTH_DIAMETER_KM = 12_742


def travel_minutes(start: tuple[float, float], end: tuple[float, float]) -> int:
    """Minutes between two (lat, lng) points, in a straight line, rounded up."""
    lat1, lng1, lat2, lng2 = map(radians, (*start, *end))
    # The haversine formula: distance between two points on a globe.
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return ceil(EARTH_DIAMETER_KM * asin(sqrt(h)) / SPEED_KM_PER_HOUR * 60)
