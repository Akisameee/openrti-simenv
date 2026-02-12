from typing import List, Tuple

from . import geod

def get_lonlat_div(
    from_lon: float, from_lat: float,
    to_lon: float, to_lat: float,
    num_points: int
) -> Tuple[List[Tuple[float, float]], float]:
    """经纬度等距插值"""
    az12, az21, total_distance = geod.inv(
        from_lon, from_lat,
        to_lon, to_lat
    )
    distances = [i * (total_distance / (num_points - 1)) for i in range(num_points)]
    points = []
    for dist in distances:
        lon, lat, _ = geod.fwd(from_lon, from_lat, az12, dist)
        points.append((lon, lat))
    return points, total_distance