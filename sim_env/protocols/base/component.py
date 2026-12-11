import logging
from enum import Enum
from math import inf
from typing import TYPE_CHECKING, ClassVar, Iterable, Iterator, cast

from simpy.events import Event, Process

from ...common import ProtocolType
from ...messages import Message, MessageType, TopologyMessage
from ...mobility import Position
from ...units.common import UnitType
from ..common import ProtocolComponent, ReceivedFrame
from .codec import DiscoveryFrame, UnknownMessageType, decode_frame, encode_discovery, encode_message
from .router import TopologyRouter
from .topology import TopologyManager

if TYPE_CHECKING:
    from ..manager import ProtocolManager


class BaseState(Enum):
    STOPPED = 'stopped'
    DISCOVERING = 'discovering'
    ACTIVE = 'active'


class BaseProtocolComponent(ProtocolComponent):
    """JSON 消息、周期位置心跳及集中式拓扑组网和选路。"""

    protocol_type: ClassVar[ProtocolType] = ProtocolType.Base

    def __init__(self, manager: "ProtocolManager") -> None:
        super().__init__(manager, initial_state=BaseState.STOPPED)
        self.topology = TopologyManager(manager.unit)
        self.router = TopologyRouter(self.topology)
        self._network_process: Process | None = None

    def start(self) -> None:
        if self.state is BaseState.STOPPED:
            self._set_state(BaseState.DISCOVERING)

    def reset(self) -> None:
        self._set_state(BaseState.STOPPED)

    def _on_state_changed(self, old_state: Enum, new_state: Enum) -> None:
        if new_state is BaseState.STOPPED:
            self._network_process = None
        elif new_state is BaseState.DISCOVERING:
            self._network_process = self.manager.env.process(self._network_loop(self.manager.time))

    def _network_loop(self, start_time: float) -> Iterator[Event]:
        env = self.manager.env
        unit = self.manager.unit
        interval = unit.team_config.heartbeat_interval
        slots = max(1, round(interval / unit.config.update_interval))
        phase = self.manager.owner % slots * unit.config.update_interval
        discovery_time = start_time + phase
        topology_time = start_time if unit.data.type == UnitType.Command else inf
        while self._network_process is env.active_process:
            deadline = min(discovery_time, topology_time)
            yield env.timeout(max(0.0, deadline - env.now))
            if self._network_process is not env.active_process:
                return
            if deadline == discovery_time:
                self._publish_discovery()
                discovery_time += interval
            if deadline == topology_time:
                self.update_topology()
                topology_time += unit.config.topology_update_interval

    def _publish_discovery(self) -> None:
        if self.state is BaseState.STOPPED:
            return
        unit = self.manager.unit
        self.topology.record_position(unit.data.uid, unit.data.pose)
        self.manager.send_bytes(
            encode_discovery(unit.data.uid, unit.data.pose),
            self.topology.networking_txid,
            self.manager.time + self.manager.lookahead,
        )

    def update_topology(self) -> None:
        if self.state is BaseState.STOPPED:
            return
        message = self.topology.update()
        if message is not None:
            self._set_state(BaseState.ACTIVE)
            self.manager.send(
                message,
                self.topology.networking_txid,
                self.manager.time + self.manager.lookahead,
            )

    def _require_active(self) -> None:
        if self.state is not BaseState.ACTIVE:
            raise RuntimeError(f'Base business traffic requires ACTIVE, current state is {self.state}')

    def validate_send(self, message: Message, txid: int) -> None:
        super().validate_send(message, txid)
        if self.state is BaseState.STOPPED:
            raise RuntimeError('Base cannot send while STOPPED')
        if message.message_type != MessageType.Topology:
            self._require_active()

    def route(self, to_uids: Iterable[int]) -> Iterable[int]:
        self._require_active()
        return self.router.iter_txids(to_uids)

    def receive(self, frame: ReceivedFrame) -> None:
        if frame.receive_rxid not in self.rxids:
            raise ValueError(f'receiver {frame.receive_rxid} is not assigned to {self.protocol_type.name}')
        if self.state is BaseState.STOPPED:
            return
        try:
            message = decode_frame(frame.payload)
        except UnknownMessageType as error:
            logging.error("%s 收到未知的 Base 消息类型 %s", self.manager.unit.data.name, error)
            return
        if isinstance(message, DiscoveryFrame):
            self.topology.record_position(
                message.from_uid, Position.from_lla(message.lon, message.lat, message.alt),
            )
            logging.debug('接收到 Base 发现帧: %s', frame)
        elif message.message_type == MessageType.Topology:
            unit = self.manager.unit
            sender = unit.federate.unit_datas.uid_map[frame.from_uid]
            if sender is not None and sender.team != unit.data.team:
                return
            self.topology.on_receive_topology(cast(TopologyMessage, message))
            self._set_state(BaseState.ACTIVE)
            logging.debug('接收到拓扑: %s', frame)
        else:
            logging.error(
                "%s 收到不支持的 Base 消息类型 %s",
                self.manager.unit.data.name, message.message_type.name,
            )

    def encode(self, message: Message) -> bytes:
        return encode_message(message)
