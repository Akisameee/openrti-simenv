import numpy as np
from typing import TYPE_CHECKING, Union, List

from sim_env.geos import AsterGDEMQuerier, geod
from .common import BaseRoute
from ..common import Position, Pose
if TYPE_CHECKING:
    from sim_env.units.common import UnitData

class AirRoute(BaseRoute):

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        pose: Pose,
        target: Position,
        threshold: float = 10.0,
        sample_distance: float = 100.0,
        min_height: float = 10.0,
        look_ahead_steps: int = 500
    ):
        self.sample_distance = sample_distance
        self.min_height = min_height
        self.look_ahead_steps = look_ahead_steps
        super().__init__(querier, pose, target, threshold)

    def _ensure_posture(self, target: Union[Position, Pose]) -> Pose:
        min_alt = self.querier.query_point(target.lon, target.lat) + self.min_height
        if target.alt < min_alt:
            target.alt = min_alt
        return super()._ensure_posture(target)
    
    def _get_next_waypoint(self) -> Position:
        az12, az21, distance = geod.inv(
            self.pose.lon, self.pose.lat,
            self.target.lon, self.target.lat
        )
        distance_steps = np.arange(self.sample_distance, distance, self.sample_distance)[:self.look_ahead_steps]
        points: List[tuple[float, float]] = []
        for distance_step in distance_steps:
            lon, lat, _ = geod.fwd(self.pose.lon, self.pose.lat, az12, distance_step)
            points.append((lon, lat))
            
        elevations = np.array(self.querier.query_batch(points))
        min_alts = elevations + self.min_height
        alt_diffs = min_alts - self.pose.alt

        if np.all(alt_diffs < 0):
            if distance_steps.shape[0] < self.look_ahead_steps:
                return self.target
            else:
                segment_alt = self.pose.alt + (self.target.alt - self.pose.alt) * (distance_steps[-1] / distance)
                return Position.from_lla(*points[-1], max(segment_alt, min_alts[-1]))
        else:
            slopes = np.divide(
                alt_diffs, distance_steps, 
                out=np.zeros_like(alt_diffs), 
                where=distance_steps != 0
            )
            max_slope_idx = np.argmax(slopes)
            return Position.from_lla(
                *points[max_slope_idx],
                min_alts[max_slope_idx]
            )
