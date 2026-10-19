import logging
from enum import Enum
from typing import Iterable, cast

from ...common import ProtocolType
from ...messages import HeartbeatMessage, Message, MessageType, TopologyMessage
from ...runtime.scheduler import EventHandle
from ...units.common import UnitType
from ..common import ProtocolComponent, ProtocolContext, ReceivedFrame
from .codec import decode_message, encode_message
from .router import TopologyRouter
from .topology import TopologyManager


class BaseState(Enum):
    STOPPED = 'stopped'
    DISCOVERING = 'discovering'
    ACTIVE = 'active'


class BaseProtocolComponent(ProtocolComponent):
    """JSON 消息、周期位置心跳及集中式拓扑组网和选路。"""

    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        if protocol_type != ProtocolType.Base:
            raise ValueError("BaseProtocolComponent requires ProtocolType.Base")
        super().__init__(protocol_type, context, initial_state=BaseState.STOPPED)
        self.topology = TopologyManager(context.unit)
        self.router = TopologyRouter(self.topology)
        self._events: list[EventHandle] = []

    def validate(self) -> None:
        if self.topology.networking_txid not in self.txids or self.topology.networking_rxid not in self.rxids:
            raise ValueError('Base networking requires the first radio pair to use Base')

    def start(self) -> None:
        if self.state is BaseState.STOPPED:
            self._set_state(BaseState.DISCOVERING)

    def reset(self) -> None:
        self._set_state(BaseState.STOPPED)

    def _on_state_changed(self, old_state: Enum, new_state: Enum) -> None:
        if new_state is BaseState.STOPPED:
            for handle in self._events:
                self.context.cancel(handle)
            self._events.clear()
            return
        if new_state is not BaseState.DISCOVERING:
            return
        unit = self.context.unit
        interval = unit.team_config.heartbeat_interval
        slots = max(1, round(interval / unit.config.update_interval))
        phase = self.context.owner % slots * unit.config.update_interval
        self._events.append(self.context.call_every(
            interval, self.heartbeat, start_time=self.context.time + phase,
        ))
        if unit.data.type == UnitType.Command:
            self._events.append(self.context.call_every(
                unit.config.topology_update_interval, self.update_topology,
                start_time=self.context.time,
            ))

    def heartbeat(self) -> None:
        if self.state is BaseState.STOPPED:
            return
        unit = self.context.unit
        message = HeartbeatMessage(
            from_uid=unit.data.uid, lon=unit.data.pose.lon, lat=unit.data.pose.lat, alt=unit.data.pose.alt,
        )
        self.topology.on_receive_heartbeat(message)
        self.context.send_message(message, self.topology.networking_txid,
                                  self.context.time + self.context.lookahead)

    def update_topology(self) -> None:
        if self.state is BaseState.STOPPED:
            return
        message = self.topology.update()
        if message is not None:
            self._set_state(BaseState.ACTIVE)
            self.context.send_message(message, self.topology.networking_txid,
                                      self.context.time + self.context.lookahead)

    def _require_active(self) -> None:
        if self.state is not BaseState.ACTIVE:
            raise RuntimeError(f'Base business traffic requires ACTIVE, current state is {self.state}')

    def validate_send(self, message: Message, txid: int) -> None:
        super().validate_send(message, txid)
        if self.state is BaseState.STOPPED:
            raise RuntimeError('Base cannot send while STOPPED')
        if message.message_type not in (MessageType.Heartbeat, MessageType.Topology):
            self._require_active()

    def route(self, to_uids: Iterable[int]) -> Iterable[int]:
        self._require_active()
        return self.router.iter_txids(to_uids)

    def receive(self, frame: ReceivedFrame) -> None:
        if frame.receive_rxid not in self.rxids:
            raise ValueError(f'receiver {frame.receive_rxid} is not assigned to {self.protocol_type.name}')
        if self.state is BaseState.STOPPED:
            return
        message = self.decode(frame.payload)
        if message.message_type == MessageType.Heartbeat:
            self.topology.on_receive_heartbeat(cast(HeartbeatMessage, message))
            logging.debug('接收到心跳: %s', frame)
        elif message.message_type == MessageType.Topology:
            unit = self.context.unit
            sender = unit.federate.unit_datas.uid_map[frame.from_uid]
            if sender is not None and sender.team != unit.data.team:
                return
            self.topology.on_receive_topology(cast(TopologyMessage, message))
            self._set_state(BaseState.ACTIVE)
            logging.debug('接收到拓扑: %s', frame)
        else:
            self.context.deliver_message(message, frame)

    def encode(self, message: Message) -> bytes:
        return encode_message(message)

    def decode(self, payload: bytes) -> Message:
        return decode_message(payload)
