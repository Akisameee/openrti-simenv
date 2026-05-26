import random
import json
import logging
from enum import Enum
from collections import deque
from pydantic import BaseModel, PrivateAttr
from typing import *
if TYPE_CHECKING:
    from ..unit_federate import UnitFederate
    from ..links import Link
    from ..links import LinkData

from sim_env.mobility import *
from sim_env.base import *
from sim_env.messages import *
from sim_env.radios import *
from sim_env.topology.base import BaseTopologyManager
from sim_env.topology.manager import SimpleTopologyManager
from sim_env.utils import *
from .base import *
from ..interactions import TransmitRequest, ReceiveTransmitRequest

class BaseUnit:
    """基础单元类"""
    type: UnitType = UnitType.BASE
    protocol_type: ProtocolType = ProtocolType.BASE
    available_task_types: List[TaskType] = [
        TaskType.MOVE,
        TaskType.RECON,
        TaskType.STRIKE,
        TaskType.JAM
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
        self.topology_manager: BaseTopologyManager = SimpleTopologyManager(self)
        self.active_incident_edges: Set[Tuple[int, int]] = set()
        self.antenna_map: Dict[Tuple[int, int], int] = {}
        self.transceiver_indices: List[int] = [
            index for index, antenna in enumerate(self.data.antennas)
            if antenna.type == AntennaType.TRANSCEIVER
        ]
        # self.destroy_event: simpy.Event = env.event()

        # self.resources: Resources = Resources()
        # self.records: RecordDeque[Record] = RecordDeque(env)
        
        # self.allies_pos: RecordDict[int, PositionRecord] = RecordDict(env)
        # self.enemies_pos: RecordDict[int, PositionRecord] = RecordDict(env)
        # self.networking_alley_uids: List[int] = []

        # self.freq_hop_tables: Dict[FrequencyBand, FrequencyHopTable] = self.team_config.freq_hop_tables
        # self.link_ptrs: Dict[Tuple[int, int], int] = {}
        # self.router: RouterSimple = RouterSimple(self)

        # self.transmit_power: float = 15.0
        # self.antennas: List[Antenna] = antennas
        # self.antenna_manager = AntennaManager(self)
        # self.modulation_type: ModulationType = random.choice(list(ModulationType))

        # self.packet_queue: simpy.Store = simpy.Store(env)
        # self.relay_records: RecordDeque[PacketRecord] = RecordDeque(env)
        self.heartbeat_count = int(self.team_config.heartbeat_interval / self.config.update_interval)
        

    @property
    def alive(self) -> bool:
        """是否存活"""
        return self.hp > 0 and self.state != UnitState.DESTROYED
    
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

    # def on_link_active(self, link_data: "LinkData") -> None:
    #     """链路激活回调"""
    #     idx, trx = self.data.antennas.get_available_trx()
    #     if trx is not None:
    #         target_uid = link_data.to_uid if link_data.from_uid == self.data.uid else link_data.from_uid
    #         self.data.antennas.set_channel(idx, link_data.freq, target_uid)
    #         self.antenna_map[link_data.edge] = idx
    #         logging.info(f"{self.data.name} 为链路 {link_data.edge} 分配天线 {idx} 频率 {link_data.freq} Hz")
    #     else: logging.warning(f"{self.data.name} 没有可用的天线来激活链路 {link_data.edge}")

    # def on_link_inactive(self, link_data: "LinkData") -> None:
    #     """链路失效回调"""
    #     idx = self.antenna_map.pop(link_data.edge, None)
    #     if idx is not None:
    #         self.data.antennas.unset_channel(idx)
    #         logging.info(f"{self.data.name} 为链路 {link_data.edge} 取消分配天线 {idx}")
    #     else: logging.warning(f"{self.data.name} 没有给链路 {link_data.edge} 分配天线")

    # def update_link(self, link: 'Link') -> None:
    #     """更新链路"""
    #     self.antenna_manager.update_antenna(link)

    # def hop(self, link: 'Link') -> None:
    #     """跳频"""
    #     self.link_ptrs[link.edge] += 1
    #     self.antenna_manager.refresh_cache()

    # =========================================================================
    # 状态转换与行为
    # =========================================================================

    @property
    def state(self) -> UnitState:
        return self.data.state

    def set_state(self, new_state: UnitState):
        if self.data.state == UnitState.DESTROYED:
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

    #     self.state = UnitState.DESTROYED
    #     self.logger.info(f"{self.name} 已被摧毁")

    def update(self) -> None:
        if self.step_handler: self.step_handler()
        else: self.step_idle()
        if not self.alive:
            self.set_state(UnitState.DESTROYED)
            logging.info(f"{self.data.name} 已被摧毁")
        timestep = int(self.federate.time / self.config.update_interval)
        if timestep % self.heartbeat_count == self.data.uid % self.heartbeat_count:
            self.heartbeat()
        self.topology_manager.update()

    def get_switch_state(self) -> UnitState:
        """切换状态"""
        if self.check_enter_moving(self.state):
            return UnitState.MOVING
        if self.check_enter_executing(self.state):
            return UnitState.EXECUTING
        # if self.check_enter_rtb(self.state):
        #     return UnitState.RTB
        else:
            return UnitState.IDLE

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
        return self.type != UnitType.COMMAND and \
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
        if old_state == UnitState.DESTROYED:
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
    
    # =========================================================================
    # 通信行为
    # =========================================================================
    # def send_packet(self, packet: Packet) -> None:
    #     """发送消息"""
    #     self.router.route_packet(packet)

    # def receive_packet(self, packet: Packet) -> None:
    #     """接收消息"""
    #     self.packet_queue.put(packet)

    def heartbeat(self) -> None:
        """心跳函数"""
        start_time = self.federate.time + self.config.lookahead + self.data.uid / 1000
        freq = int(self.team_config.networking_freq)
        heartbeat_message = HeartbeatMessage(
            from_uid=self.data.uid,
            lon=self.data.pose.lon,
            lat=self.data.pose.lat,
            alt=self.data.pose.alt,
        )
        self.topology_manager.on_receive_heartbeat(heartbeat_message)
        transmit_request = TransmitRequest.model_construct_fast(
            time=start_time,
            from_uid=self.data.uid,
            to_uids=[],
            cast_type=CastType.BROADCAST,
            next_hops=[],
            freq=freq,
            message_type=MessageType.HEARTBEAT,
            payload=json.dumps(heartbeat_message.model_dump(mode="json")).encode()
        )
        self.federate.send(
            transmit_request,
            target_time=start_time
        )

    def on_receive_heartbeat(self, packet: ReceiveTransmitRequest) -> None:
        sender = self.federate.unit_datas.uid_map[packet.from_uid]
        protocol_type = sender.protocol_type if sender is not None else self.data.protocol_type
        heartbeat_message = self.topology_manager.heartbeat_message_cls.from_payload(
            protocol_type,
            "",
            json.loads(packet.payload.decode())
        )
        self.topology_manager.on_receive_heartbeat(heartbeat_message)
        logging.debug(f"接收到心跳: {packet}")

    def on_receive_packet(self, packet: ReceiveTransmitRequest) -> None:
        if packet.message_type == MessageType.TOPOLOGY:
            sender = self.federate.unit_datas.uid_map[packet.from_uid]
            protocol_type = sender.protocol_type if sender is not None else self.data.protocol_type
            topology_message = self.topology_manager.topology_message_cls.from_payload(
                protocol_type,
                "",
                json.loads(packet.payload.decode())
            )
            self.topology_manager.on_receive_topology(topology_message)
        logging.debug(f"接收到数据: {packet}")

    def apply_topology_message(self, topology_message: TopologyMessage) -> None:
        desired_links = {
            link.to_uid: int(link.freq_band.midpoint)
            for link in topology_message.topology.get(self.data.uid, [])
        }
        used_indices = set()
        changed = False

        for edge in list(self.antenna_map.keys()):
            to_uid = edge[1]
            if to_uid in desired_links:
                used_indices.add(self.antenna_map[edge])
                continue
            antenna_idx = self.antenna_map.pop(edge)
            self.data.antennas.unset_channel(antenna_idx)
            self.active_incident_edges.discard(edge)
            changed = True
            logging.debug(f"{self.data.name} 释放拓扑链路 {edge} 的天线 {antenna_idx}")

        for to_uid, freq in sorted(desired_links.items()):
            edge = (self.data.uid, to_uid)
            antenna_idx = self.antenna_map.get(edge)
            if antenna_idx is None:
                antenna_idx = next(
                    (
                        idx for idx in self.transceiver_indices
                        if idx not in used_indices
                    ),
                    None
                )
                if antenna_idx is None:
                    logging.warning(
                        f"{self.data.name} 没有空闲收发天线来应用拓扑链路 {edge}"
                    )
                    continue
                self.antenna_map[edge] = antenna_idx
                changed = True
                logging.debug(f"{self.data.name} 为拓扑链路 {edge} 分配天线 {antenna_idx}")

            antenna = self.data.antennas[antenna_idx]
            if antenna.freq != freq or antenna.target_uid != to_uid:
                self.data.antennas.set_channel(antenna_idx, freq, to_uid)
                changed = True

            peer_unit = self.federate.unit_datas.uid_map[to_uid]
            if peer_unit is not None:
                antenna.set_azim_elev(self.data.pose.azim_elev_to(peer_unit.pose))
                changed = True

            used_indices.add(antenna_idx)
            self.active_incident_edges.add(edge)

        if changed:
            self.data.sync_attrs(self.federate.ambassador, "antennas")

    # def heartbeat_loop(self) -> Generator[simpy.Timeout, Any, None]:
    #     """心跳循环"""
    #     yield self.env.timeout(random.uniform(0, self.team_config.heartbeat_interval))
    #     while self.alive:
    #         self.heartbeat()
    #         yield self.env.timeout(self.team_config.heartbeat_interval)

    # def handle_alley_position(self, message: PositionMessage) -> Position:
    #     """处理友方位置信息"""
    #     alley_position = Position.from_lla(
    #         lon=message.lon,
    #         lat=message.lat,
    #         alt=message.alt
    #     )

    #     if message.from_uid in self.allies_pos:
    #         alley_position_record = self.allies_pos[message.from_uid]
    #         alley_position_record.__dict__["time"] = self.env.now
    #         alley_position_record.__dict__["position"] = alley_position
    #     else:
    #         alley_unit = self.env.units.get(message.from_uid, None)
    #         if alley_unit is None: return alley_position
    #         alley_position_record = PositionRecord.model_construct(
    #             destroy_event=alley_unit.destroy_event,
    #             from_uid=message.from_uid,
    #             position=alley_position
    #         )
    #         self.allies_pos.add(message.from_uid, alley_position_record)
    #     return alley_position

    # def handle_enemy_position(self, message: PositionMessage) -> Optional[Position]:
    #     """处理敌方位置信息"""
    #     if message.from_uid not in self.env.units:
    #         return None
    #     enemy_position = Position.from_lla(
    #         lon=message.lon,
    #         lat=message.lat,
    #         alt=message.alt
    #     )

    #     if self.state == UnitState.EXECUTING and self.current_task:
    #         if self.current_task.target_uid == message.from_uid:
    #             self.current_task.__dict__["position"] = enemy_position
    #             self.current_route.update_target(enemy_position)
        
    #     if message.from_uid in self.enemies_pos:
    #         enemy_position_record = self.enemies_pos[message.from_uid]
    #         enemy_position_record.__dict__["time"] = self.env.now
    #         enemy_position_record.__dict__["position"] = enemy_position
    #     else:
    #         enemy_unit = self.env.units.get(message.from_uid, None)
    #         if enemy_unit is None: return None
    #         enemy_position_record = PositionRecord.model_construct(
    #             destroy_event=enemy_unit.destroy_event,
    #             from_uid=message.from_uid,
    #             position=enemy_position
    #         )
    #         self.enemies_pos.add(message.from_uid, enemy_position_record)
    #     return enemy_position

    # def handle_position_message(self, packet: Packet):
    #     """处理位置消息"""
    #     assert packet.message_type == MessageType.POSITION
    #     assert isinstance(packet.message, PositionMessage)
    #     if self.check_allies(packet.message.from_uid):
    #         self.handle_alley_position(packet.message)
    #     else:
    #         self.handle_enemy_position(packet.message)
    #     self.relay_packet(packet)

    # def handle_task_message(self, packet: Packet) -> None:
    #     """处理命令消息"""
    #     assert packet.message_type == MessageType.TASK
    #     assert isinstance(packet.message, TaskMessage)
    #     if packet.message.exec_uid == self.uid:
    #         if packet.message.tid in [task.tid for task in self.tasks]:
    #             return
    #         if packet.message.task_type not in self.available_task_types:
    #             self.logger.warning(f"{self.name} 任务类型 {packet.message.task_type} 不可用")
    #             return
    #         target_unit = self.env.units.get(packet.message.target_uid, None)
    #         if target_unit is None:
    #             self.logger.warning(f"{self.name} 找不到目标 {packet.message.target_uid}")
    #             return
    #         task = Task(
    #             lifetime=self.config.task_lifetime,
    #             destroy_event=target_unit.destroy_event,
    #             type=packet.message.task_type,
    #             tid=packet.message.tid,
    #             target_uid=packet.message.target_uid,
    #             position=Position.from_lla(
    #                 lon=packet.message.lon,
    #                 lat=packet.message.lat,
    #                 alt=packet.message.alt
    #             ),
    #             resources=Resources(
    #                 recon=packet.message.recon,
    #                 strike=packet.message.strike,
    #                 jam=packet.message.jam,
    #                 comm=packet.message.comm
    #             )
    #         )
    #         self.tasks.add(task)
    #         self.state = UnitState.EXECUTING
    #     else:
    #         self.relay_packet(packet)
    
    # def relay_packet(self, packet: Packet) -> None:
    #     """转发数据包"""
    #     if not self.alive:
    #         return
    #     if packet.pid in [record.pid for record in self.relay_records]:
    #         return
    #     self.send_packet(packet)
    #     self.relay_records.add(PacketRecord.model_construct(
    #         lifetime=self.env.config.simple_record_lifetime * 5,
    #         pid=packet.pid,
    #     ))

    # def action(self, packet: Packet) -> None:
    #     """处理数据包"""
    #     if not self.alive:
    #         return
    #     if packet.message_type == MessageType.POSITION:
    #         self.handle_position_message(packet)
    #     elif packet.message_type == MessageType.TASK:
    #         self.handle_task_message(packet)
    #     else:
    #         raise ValueError(f"无效的消息类型: {packet.message_type}")
        
    # def action_loop(self) -> Generator[simpy.Timeout, Any, None]:
    #     """单元的主要行为循环"""
    #     while self.alive:
    #         packet: Packet = yield self.packet_queue.get()
    #         self.action(packet)

    # def set_destroyed(self) -> None:
    #     self.state = UnitState.DESTROYED
    
    # def set_idle(self) -> None:
    #     self.state = UnitState.IDLE

    # def remove(self) -> None:
    #     self.state = UnitState.DESTROYED
    #     if self.uid in self.env.team_graphs[self.team]:
    #         self.env.team_graphs[self.team].remove_node(self.uid)
    #     del self.env.units[self.uid]
    #     if self.type == UnitType.COMMAND:
    #         del self.env.command_units[self.team]
    
    # def to_dict(self, mode: Literal["full", "minimal"] = "full") -> dict[str, Any]:
    #     data = {
    #         "uid": self.uid,
    #         "name": self.name,
    #         "team": self.team.name,
    #         "type": self.type.name,
    #         "protocol_type": self.protocol_type.name,
    #         "pose": self.pose.model_dump(mode="json"),
    #         "target": self.mobility_manager.target.model_dump(mode="json"),
    #         "hp": self.hp,
    #         "state": self.state.name,
    #         "resources": self.resources.model_dump(mode="json"),
    #         "records": [record.model_dump(mode="json") for record in self.records],
    #         "tasks": [task.model_dump(mode="json") for task in self.tasks],
    #         "freq_bands": {
    #             lid: self.get_band(self.env.links[lid])
    #             for lid in self.link_ptrs
    #         },
    #         "transmit_power": self.transmit_power,
    #         "antennas": [antenna.model_dump(mode="json") for antenna in self.antennas],
    #         "modulation_type": self.modulation_type.value
    #     }
    #     if mode == "full":
    #         pass
            
    #     return data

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
