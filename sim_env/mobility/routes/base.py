from typing import TYPE_CHECKING, Optional, Union, TypeVar, Deque, Generic
if TYPE_CHECKING:
    from sim_env.units.base_unit import BaseUnit

from ..base import Position, Pose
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
        self.target = target.model_copy()
        self._next_waypoint = None
        self.threshold = threshold

    def _ensure_posture(self, target: Union[Position, Pose]) -> Pose:
        if isinstance(target, Position) and not isinstance(target, Pose):
            target = Pose.from_pos(target, self.pose.roll, self.pose.pitch, self.pose.yaw)
            target.azim_elev = self.pose.azim_elev_to(target)
        return target
    
    def near_enough(self, pos1: Position, pos2: Position) -> bool:
        return pos1.distance(pos2) < self.threshold
    
    def check_arrived(self, target: Position) -> bool:
        return self.pose.distance(target) < self.threshold
    
    @property
    def arrived(self) -> bool:
        return self.check_arrived(self._next_waypoint)
        
    @property
    def arrived_target(self) -> bool:
        return self.check_arrived(self.target)
    
    @property
    def next_waypoint(self) -> Optional[Pose]:
        if not self._next_waypoint:
            self._next_waypoint = self._ensure_posture(self._get_next_waypoint())
        if self.arrived:
            if self.arrived_target:
                return None
            else:
                self._next_waypoint = self._ensure_posture(self._get_next_waypoint())
                return self._next_waypoint
        else:
            return self._next_waypoint
        
    def update_target(self, target: Position) -> None:
        self.target = target.model_copy()
        self._next_waypoint = None
        
    def _get_next_waypoint(self) -> Position:
        raise NotImplementedError


T = TypeVar("T", bound="BaseRoute")

class RouteDeque(Deque[T], Generic[T]):
    def __init__(self, unit: "BaseUnit"):
        super().__init__()
        self.unit = unit

    @property
    def target(self) -> Optional[Position]:
        if len(self) > 0:
            return self[0].target

    @property
    def arrived(self) -> bool:
        if len(self) > 0 and self[0].arrived:
            return True
        return False
    
    @property
    def next_waypoint(self) -> Optional[Pose]:
        while len(self) > 0:
            waypoint = self[0].next_waypoint
            if waypoint:
                return waypoint
            else:
                self.popleft()
        return None
        
class DirectRoute(BaseRoute):
    
    def _get_next_waypoint(self) -> Position:
        return self.target
    