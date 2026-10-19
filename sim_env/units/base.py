import logging
from enum import Enum
from collections import deque
from pydantic import BaseModel, PrivateAttr
from typing import *
if TYPE_CHECKING:
    from ..unit_federate import UnitFederate

from sim_env.mobility import *
from sim_env.common import *
from sim_env.messages import *
from sim_env.protocols import ProtocolManager
from sim_env.radios import *
from sim_env.utils import *
from .common import *

class BaseUnit:
    """基础单元类"""
    type: UnitType = UnitType.Base
    available_task_types: List[TaskType] = [
        TaskType.Move,
        TaskType.Recon,
        TaskType.Strike,
        TaskType.Jam
    ]
    _registry: Dict[UnitType, Type["BaseUnit"]] = {}

    def __init_subclass__(cls, unit_type: UnitType = None, **kwargs):
        super().__init_subclass__(**kwargs)
        if unit_type is not None:
            cls._registry[unit_type] = cls
    
    def __init__(
        self,
        federate: 'UnitFederate',
        data: UnitData
    ):
        self.federate: 'UnitFederate' = federate
        self.config = federate.config
        self.team_config = federate.config.team_configs[data.team]
        self.data = data

        self.target_queue: deque[Pose] = deque()
        self.hp: float = 100.0
        self.step_handler: Callable[[], None] = None
        self.tasks: List[Task] = []
        self.set_state(self.data.state)
        self._alley_uids = None
        self.protocol_manager = ProtocolManager(
            self,
            federate.scheduler,
            federate.emit_radio_signal,
        )

    @property
    def alive(self) -> bool:
        """是否存活"""
        return self.hp > 0 and self.state != UnitState.Destroyed
    
    @property
    def current_task(self) -> Optional[Task]:
        """当前任务"""
        return self.tasks[0] if self.tasks else None
    
    def check_allies(self, uid: int) -> bool:
        """检查是否是盟友"""
        if not self._alley_uids:
            self._alley_uids = [
                unit.uid for unit in self.federate.unit_datas.get_units(team=self.data.team)
            ]
        return uid in self._alley_uids
    
    def distance(self, other: 'BaseUnit') -> float:
        """计算距离"""
        return self.data.pose.distance(other.data.pose)
    
    def waypoint_reached(self, waypoint: Position) -> bool:
        """是否已到达目标点"""
        return self.data.pose.distance(waypoint) < 10.0
    
    def in_range(
        self,
        position: Position,
        range: float = None,
        azimuth: float = None,
        azimuth_width: float = None
    ) -> bool:
        """判断是否在范围内"""
        if range is not None:
            is_in_range = self.data.pose.distance(position) < range
            if not is_in_range: return False
        else: is_in_range = True
        
        if azimuth_width is not None:
            azimuth = azimuth if azimuth is not None else self.data.pose.azimuth
            is_in_width = abs(self.data.pose.azimuth_to(position) - azimuth) < azimuth_width / 2
        else: is_in_width = True
            
        return is_in_range and is_in_width
    
    # =========================================================================
    # 链路与跳频
    # =========================================================================
    
    # def get_band(self, link: 'Link') -> Optional[FrequencyBand]:
    #     """获取频段"""
    #     if link.edge not in self.link_ptrs:
    #         return None
    #     else:
    #         ptr = self.link_ptrs[link.edge]
    #         return self.freq_hop_tables[link.freq_band].get_band(ptr)

    # def update_link(self, link: 'Link') -> None:
    #     """更新链路"""
    #     self.antenna_manager.update_antenna(link)

    # =========================================================================
    # 状态转换与行为
    # =========================================================================

    @property
    def state(self) -> UnitState:
        return self.data.state

    def set_state(self, new_state: UnitState):
        if self.data.state == UnitState.Destroyed:
            print(f"{self.data.name} 已被摧毁, 状态转换失败")
            return
        old_state = self.data.state
        exit_handler = getattr(self, f"on_exit_{old_state.name.lower()}", None)
        if exit_handler: exit_handler()

        self.data.set_attr_fast("state", new_state)
        enter_handler = getattr(self, f"on_enter_{new_state.name.lower()}", None)
        if enter_handler: enter_handler(old_state)

        self.step_handler = getattr(self, f"step_{new_state.name.lower()}", None)
        if new_state != old_state:
            self.data.sync_attrs(self.federate.ambassador, "state")

    # def update_loop(self) -> Generator[simpy.Timeout, Any, None]:
    #     """统一的主循环: 根据当前状态分发逻辑"""
    #     yield self.federate.timeout(random.uniform(0, self.federate.config.update_interval))
    #     while self.alive:
    #         step_handler = getattr(self, f"step_{self.state.value}", None)
    #         if step_handler: step_handler()
    #         self._handle_mobility_update()
    #         yield self.federate.timeout(self.federate.config.update_interval)

    #     self.state = UnitState.Destroyed
    #     self.logger.info(f"{self.name} 已被摧毁")

    def update(self) -> None:
        if self.step_handler: self.step_handler()
        else: self.step_idle()
        if not self.alive:
            self.set_state(UnitState.Destroyed)
            logging.info("%s 已被摧毁", self.data.name)

    def get_switch_state(self) -> UnitState:
        """切换状态"""
        if self.check_enter_moving(self.state):
            return UnitState.Moving
        if self.check_enter_executing(self.state):
            return UnitState.Executing
        # if self.check_enter_rtb(self.state):
        #     return UnitState.RTB
        else:
            return UnitState.Idle

    # --- IDLE 状态 ---
    def on_enter_idle(self, old_state: UnitState):
        pass

    def step_idle(self):
        new_state = self.get_switch_state()
        if new_state != self.state:
            self.set_state(new_state)

    # --- MOVING 状态 ---
    def check_enter_moving(self, old_state: UnitState) -> bool:
        return len(self.target_queue) > 0
    
    def on_enter_moving(self, old_state: UnitState):
        if self.target_queue:
            self._sync_target(self.target_queue[0])

    def step_moving(self):
        new_state = self.get_switch_state()
        if new_state != self.state:
            self.set_state(new_state)

    # --- RTB 状态 ---
    def check_enter_rtb(self, old_state: UnitState) -> bool:
        return self.type != UnitType.Command and \
            self.command_uid not in self.networking_alley_uids and \
            self.command_uid in self.allies_pos

    def on_enter_rtb(self, old_state: UnitState):
        self.target_queue.clear()
        self.target_queue.append(self._ensure_posture(self.allies_pos[self.command_uid].position))
        self._sync_target(self.target_queue[0])

    def step_rtb(self):
        new_state = self.get_switch_state()
        if new_state != self.state:
            self.set_state(new_state)

    # --- EXECUTING 状态 ---
    def check_enter_executing(self, old_state: UnitState) -> bool:
        return self.current_task is not None
    
    def on_enter_executing(self, old_state: UnitState):
        task = self.current_task
        self.target_queue.clear()
        self.target_queue.append(self._ensure_posture(task.position))
        self._sync_target(self.target_queue[0])
        logging.debug(
            f"{self.data.name} 执行任务 {task.tid}: {task.type.name}[{task.target_uid}]" + \
            f"({task.position.lon:.2f}, " + \
            f"{task.position.lat:.2f}, " + \
            f"{task.position.alt:.2f})"
        )

    def step_executing(self):
        new_state = self.get_switch_state()
        if new_state != self.state:
            self.set_state(new_state)

    # --- DESTROYED 状态 ---
    def on_enter_destroyed(self, old_state: UnitState):
        if old_state == UnitState.Destroyed:
            return
        for record in self.records:
            record.destroy()
        
        self.federate.topology_managers[self.team].destroy_queue.put(self)
        
        for edge in list(self.link_ptrs.keys()):
            if edge in self.federate.links:
                self.federate.remove_link(self.federate.links[edge])

        if not self.destroy_event.triggered:
            self.destroy_event.succeed()

    def _ensure_posture(self, target: Union[Position, Pose]) -> Pose:
        if isinstance(target, Position) and not isinstance(target, Pose):
            target = Pose.from_pos(target, *self.data.pose.rpy)
            target.azim_elev = self.data.pose.azim_elev_to(target)
        return target

    def _sync_target(self, target: Union[Position, Pose]) -> None:
        self.data.target.patch(self._ensure_posture(target))
        self.data.sync_attrs(self.federate.ambassador, "target")
    
    def add_waypoint(self, target: Union[Position, Pose]) -> None:
        """添加路径点到队列末尾"""
        self.target_queue.append(self._ensure_posture(target))
        self.set_state(self.get_switch_state())

    def set_waypoint(self, target: Union[Position, Pose]) -> None:
        """覆盖当前路径点，前往新目标"""
        self.target_queue.clear()
        self.target_queue.append(self._ensure_posture(target))
        self.set_state(self.get_switch_state())

    def on_arrived_target(self) -> None:
        if self.target_queue:
            self.target_queue.popleft()
        if self.target_queue:
            self._sync_target(self.target_queue[0])
        # self.set_state(self.get_switch_state())
    
    @classmethod
    def from_dict(
        cls: Type["BaseUnit"],
        federate: "UnitFederate",
        **kwargs
    ) -> "BaseUnit":
        data = UnitData.model_validate(kwargs)
        return cls.from_data(federate, data)
    
    
    @classmethod
    def from_data(
        cls: Type["BaseUnit"],
        federate: "UnitFederate",
        data: UnitData
    ) -> "BaseUnit":
        unit_cls = cls._registry.get(data.type, BaseUnit)
        return unit_cls(
            federate = federate,
            data = data
        )
