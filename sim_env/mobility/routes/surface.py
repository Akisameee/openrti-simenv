from typing import Union
from sim_env.geos import AsterGDEMQuerier

from .common import BaseRoute
from ..common import Position, Pose

class SurfaceRoute(BaseRoute):

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        pose: Pose,
        target: Position,
        threshold: float = 10.0
    ):
        super().__init__(querier, pose, target, threshold)

    def _ensure_posture(self, target: Union[Position, Pose]) -> Pose:
        target_alt = self.querier.query_point(target.lon, target.lat)
        if not abs(target_alt) < self.threshold:
            raise ValueError("目标位置高度大于 0 米，无法抵达")
        if target.alt > 0.0 or target.alt < 0.0:
            target.alt = 0.0
        return super()._ensure_posture(target)

    def _get_next_waypoint(self) -> Position: pass