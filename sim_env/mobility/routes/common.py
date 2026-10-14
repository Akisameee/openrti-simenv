from typing import TYPE_CHECKING, Union

from ..common import Position, Pose
from sim_env.geos import AsterGDEMQuerier


class BaseRoute:

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        pose: Pose,
        target: Position,
        threshold: float = 10.0
    ):
        self.querier = querier
        self.pose = pose
        self.threshold = threshold
        self.target = self._ensure_posture(target.model_copy())
        self.next_waypoint = self._ensure_posture(self._get_next_waypoint())
        # Startup/no-op targets should not emit ArrivedTarget immediately.
        self._arrived_target = self.check_arrived(self.target)

    def _ensure_posture(self, target: Union[Position, Pose]) -> Pose:
        if isinstance(target, Position) and not isinstance(target, Pose):
            target = Pose.from_pos(target, self.pose.roll, self.pose.pitch, self.pose.yaw)
            target.azim_elev = self.pose.azim_elev_to(target)
        return target
    
    def check_arrived(self, target: Position) -> bool:
        return self.pose.distance(target) < self.threshold
        
    def update(self) -> bool:
        if self._arrived_target:
            return False
        if self.check_arrived(self.next_waypoint):
            if self.check_arrived(self.target):
                self._arrived_target = True
                return True
            else:
                self.next_waypoint = self._ensure_posture(self._get_next_waypoint())
        return False

    def update_target(self, target: Position) -> None:
        self.target = self._ensure_posture(target.model_copy())
        self.next_waypoint = self._ensure_posture(self._get_next_waypoint())
        self._arrived_target = self.check_arrived(self.target)
        
    def _get_next_waypoint(self) -> Position:
        raise NotImplementedError

        
class DirectRoute(BaseRoute):
    
    def _get_next_waypoint(self) -> Position:
        return self.target
    
