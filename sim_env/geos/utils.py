from typing import List, Tuple
from pydantic import BaseModel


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


class LLBBox(BaseModel):
    lon_min: float
    lon_max: float
    lat_min: float
    lat_max: float

    @property
    def lon_range(self) -> Tuple[float, float]:
        return (self.lon_min, self.lon_max)
    
    @property
    def lat_range(self) -> Tuple[float, float]:
        return (self.lat_min, self.lat_max)
    
    @property
    def lon_dist(self) -> float:
        return self.lon_max - self.lon_min
    
    @property
    def lat_dist(self) -> float:
        return self.lat_max - self.lat_min
    
    @property
    def center(self) -> Tuple[float, float]:
        return (self.lon_min + self.lon_max) / 2.0, (self.lat_min + self.lat_max) / 2.0
    
    def contains(self, area: 'LLBBox') -> bool: 
        return self.lon_min <= area.lon_min and self.lon_max >= area.lon_max and \
            self.lat_min <= area.lat_min and self.lat_max >= area.lat_max
        
    def __hash__(self):
        return hash((self.lon_min, self.lon_max, self.lat_min, self.lat_max))