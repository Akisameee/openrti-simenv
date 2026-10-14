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
from sim_env.protocols import ProtocolManager, ReceivedFrame
from sim_env.radios import *
from sim_env.topology.common import BaseTopologyManager
from sim_env.topology.manager import SimpleTopologyManager
from sim_env.topology.router import TopologyRouter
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
        self.topology_manager: BaseTopologyManager = SimpleTopologyManager(self)
        self.router = TopologyRouter(self)
        self.protocol_manager = ProtocolManager(
            self,
            federate.scheduler,
            federate.emit_radio_signal,
        )
        self.protocol_manager.bind_message(
            MessageType.Heartbeat,
            self._on_heartbeat_message,
        )
        self.protocol_manager.bind_message(
            MessageType.Topology,
            self._on_topology_message,
        )
        self.active_incident_edges: Set[Tuple[int, int]] = set()
        self.radio_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
        self.transceiver_ids: List[Tuple[int, int]] = list(zip(
            self.data.txids[1:],
            self.data.rxids[1:],
        ))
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
        # self.modulation_type: ModulationType = random.choice(list(ModulationType))

        # self.packet_queue: simpy.Store = simpy.Store(env)
        # self.relay_records: RecordDeque[PacketRecord] = RecordDeque(env)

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
        heartbeat_message = HeartbeatMessage(
            from_uid=self.data.uid,
            lon=self.data.pose.lon,
            lat=self.data.pose.lat,
            alt=self.data.pose.alt,
        )
        self.topology_manager.on_receive_heartbeat(heartbeat_message)
        self.protocol_manager.send(
            heartbeat_message,
            self.topology_manager.networking_txid,
            self.federate.time + self.config.lookahead,
        )

    def update_topology(self) -> None:
        topology_message = self.topology_manager.update()
        if topology_message is None:
            return
        self.protocol_manager.send(
            topology_message,
            self.topology_manager.networking_txid,
            self.federate.time + self.config.lookahead,
        )

    def send_message_to_uids(
        self,
        message: Message,
        to_uids: Iterable[int],
        start_time: float,
    ) -> None:
        for txid in self.router.iter_txids(to_uids):
            self.protocol_manager.send(message, txid, start_time)

    def _on_heartbeat_message(
        self,
        message: Message,
        frame: ReceivedFrame,
    ) -> None:
        self.topology_manager.on_receive_heartbeat(cast(HeartbeatMessage, message))
        logging.debug("接收到心跳: %s", frame)

    def _on_topology_message(
        self,
        message: Message,
        frame: ReceivedFrame,
    ) -> None:
        sender = self.federate.unit_datas.uid_map[frame.from_uid]
        if sender is not None and sender.team != self.data.team:
            return
        self.topology_manager.on_receive_topology(cast(TopologyMessage, message))
        logging.debug("接收到拓扑: %s", frame)

    def _get_freq_protocol_type(self, freq_band: FrequencyBand) -> ProtocolType:
        protocol_types = {
            freq_range.protocol_type
            for freq_range in self.team_config.freq_ranges
            if freq_range.freq_min <= freq_band.freq_min
            and freq_range.freq_max >= freq_band.freq_max
        }
        if len(protocol_types) != 1:
            raise ValueError(f"频段 {freq_band} 无法映射到唯一协议")
        return protocol_types.pop()

    def _get_radio_pair_protocol(self, radio_ids: Tuple[int, int]) -> ProtocolType:
        txid, rxid = radio_ids
        transmitter = self.federate.radio_transmitters.get_radio(txid)
        receiver = self.federate.radio_receivers.get_radio(rxid)
        if transmitter is None or receiver is None:
            raise KeyError(f"{self.data.name} 找不到收发机 {txid}/{rxid}")
        if transmitter.protocol_type != receiver.protocol_type:
            raise ValueError(f"收发机 {txid}/{rxid} 的协议类型不一致")
        return transmitter.protocol_type

    def apply_topology_message(self, topology_message: TopologyMessage) -> None:
        desired_links = {
            link.to_uid: link.freq_band
            for link in topology_message.topology.get(self.data.uid, [])
        }
        used_radio_ids = set()

        for edge in list(self.radio_map.keys()):
            to_uid = edge[1]
            if to_uid in desired_links:
                radio_ids = self.radio_map[edge]
                protocol_type = self._get_freq_protocol_type(desired_links[to_uid])
                if self._get_radio_pair_protocol(radio_ids) == protocol_type:
                    used_radio_ids.add(radio_ids)
                    continue
            txid, rxid = self.radio_map.pop(edge)
            self.topology_manager.unset_radio_channel(txid, rxid)
            self.active_incident_edges.discard(edge)
            logging.debug("%s 释放拓扑链路 %s 的收发机 %s/%s", self.data.name, edge, txid, rxid)

        for to_uid, freq_band in sorted(desired_links.items()):
            edge = (self.data.uid, to_uid)
            protocol_type = self._get_freq_protocol_type(freq_band)
            radio_ids = self.radio_map.get(edge)
            if radio_ids is None:
                radio_ids = next(
                    (
                        ids for ids in self.transceiver_ids
                        if ids not in used_radio_ids
                        and self._get_radio_pair_protocol(ids) == protocol_type
                    ),
                    None
                )
                if radio_ids is None:
                    logging.warning(
                        "%s 没有空闲的 %s 收发机来应用拓扑链路 %s",
                        self.data.name,
                        protocol_type.name,
                        edge,
                    )
                    continue
                self.radio_map[edge] = radio_ids
                logging.debug("%s 为拓扑链路 %s 分配收发机 %s/%s", self.data.name, edge, *radio_ids)

            txid, rxid = radio_ids
            transmitter = self.federate.radio_transmitters.get_radio(txid)
            receiver = self.federate.radio_receivers.get_radio(rxid)
            if transmitter is None or receiver is None:
                raise KeyError(f"{self.data.name} 找不到收发机 {txid}/{rxid}")
            if transmitter.host_uid != self.data.uid:
                raise ValueError(f"发射机 {txid} 不属于节点 {self.data.uid}")
            if receiver.host_uid != self.data.uid:
                raise ValueError(f"接收机 {rxid} 不属于节点 {self.data.uid}")
            if (
                transmitter.freq_band != freq_band
                or receiver.freq_band != freq_band
            ):
                self.topology_manager.set_radio_channel(txid, rxid, freq_band)

            peer_unit = self.federate.unit_datas.uid_map[to_uid]
            if peer_unit is not None:
                self.topology_manager.point_radio_channel(txid, rxid, peer_unit.pose)

            used_radio_ids.add(radio_ids)
            self.active_incident_edges.add(edge)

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

    #     if self.state == UnitState.Executing and self.current_task:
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
    #     assert packet.message_type == MessageType.Task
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
    #         self.state = UnitState.Executing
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
    #     elif packet.message_type == MessageType.Task:
    #         self.handle_task_message(packet)
    #     else:
    #         raise ValueError(f"无效的消息类型: {packet.message_type}")
        
    # def action_loop(self) -> Generator[simpy.Timeout, Any, None]:
    #     """单元的主要行为循环"""
    #     while self.alive:
    #         packet: Packet = yield self.packet_queue.get()
    #         self.action(packet)

    # def set_destroyed(self) -> None:
    #     self.state = UnitState.Destroyed
    
    # def set_idle(self) -> None:
    #     self.state = UnitState.Idle

    # def remove(self) -> None:
    #     self.state = UnitState.Destroyed
    #     if self.uid in self.env.team_graphs[self.team]:
    #         self.env.team_graphs[self.team].remove_node(self.uid)
    #     del self.env.units[self.uid]
    #     if self.type == UnitType.Command:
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
