import logging
from enum import Enum
from typing import TYPE_CHECKING, Callable, ClassVar, Iterable

from ..common import ProtocolType
from ..messages import Message, MessageType
from ..radios import RadioReceiver, RadioTransmitter
from ..runtime.scheduler import EventHandle, EventInterval, LogicalTimeScheduler
from .clock import ProtocolClock
from .common import ProtocolComponent, ReceivedFrame, ScheduledFrame
from .base import BaseProtocolComponent
from .link16 import Link16ProtocolComponent
from .olsrv2.protocol import OLSRv2Protocol
from .tdma import FixedTDMAProtocolComponent

if TYPE_CHECKING:
    from ..interactions import RadioSignal
    from ..units import BaseUnit


MessageHandler = Callable[[Message, ReceivedFrame], None]


class ProtocolManager:
    component_factories: ClassVar[dict[ProtocolType, type[ProtocolComponent]]] = {
        implementation.protocol_type: implementation
        for implementation in (BaseProtocolComponent, Link16ProtocolComponent, OLSRv2Protocol)
    }

    def __init__(
        self,
        unit: "BaseUnit",
        scheduler: LogicalTimeScheduler,
        send_signal: Callable[["RadioSignal", float], None],
    ) -> None:
        self.unit = unit
        self.scheduler = scheduler
        self.clock = ProtocolClock(lambda: self.time)
        self._send_signal = send_signal
        self.components: dict[ProtocolType, ProtocolComponent] = {}
        # 实际发射机 ID 到负责编码和时序的协议组件。
        self.tx_components: dict[int, ProtocolComponent] = {}
        # 实际接收机 ID 到负责解码和分发的协议组件。
        self.rx_components: dict[int, ProtocolComponent] = {}
        self._transmitters: dict[int, RadioTransmitter] = {}
        # 语义消息类型到 Unit 业务处理器。
        self._message_handlers: dict[MessageType, MessageHandler] = {}

    @property
    def owner(self) -> int:
        return self.unit.data.uid

    @property
    def time(self) -> float:
        return self.unit.federate.time

    @property
    def lookahead(self) -> float:
        return self.unit.config.lookahead

    def call_at(
        self,
        time: float,
        callback: Callable[[], None],
        *,
        priority: int = 0,
        name: str | None = None,
    ) -> EventHandle:
        return self.scheduler.call_at(
            time,
            callback,
            priority=priority,
            owner=self.owner,
            name=name,
        )

    def call_every(
        self,
        interval: EventInterval,
        callback: Callable[[], None],
        *,
        start_time: float,
        priority: int = 0,
        name: str | None = None,
    ) -> EventHandle:
        return self.scheduler.call_every(
            interval,
            callback,
            start_time=start_time,
            priority=priority,
            owner=self.owner,
            name=name,
        )

    @classmethod
    def register_component(cls, implementation: type[ProtocolComponent]) -> None:
        protocol_type = implementation.protocol_type
        if not isinstance(protocol_type, ProtocolType):
            raise TypeError(f'{implementation.__name__} must declare a class-level protocol_type')
        cls.component_factories[protocol_type] = implementation

    def bind_message(self, message_type: MessageType, handler: MessageHandler) -> None:
        if message_type in self._message_handlers:
            raise ValueError(f"Duplicate message handler: {message_type.name}")
        self._message_handlers[message_type] = handler

    @property
    def ready(self) -> bool:
        return (
            set(self.tx_components) == set(self.unit.data.txids)
            and set(self.rx_components) == set(self.unit.data.rxids)
        )

    def validate(self) -> None:
        if len(set(self.unit.data.txids)) != len(self.unit.data.txids):
            raise ValueError(f"Unit {self.unit.data.uid} declares duplicate transmitter IDs")
        if len(set(self.unit.data.rxids)) != len(self.unit.data.rxids):
            raise ValueError(f"Unit {self.unit.data.uid} declares duplicate receiver IDs")
        if not self.ready:
            missing_txids = set(self.unit.data.txids) - set(self.tx_components)
            missing_rxids = set(self.unit.data.rxids) - set(self.rx_components)
            raise ValueError(
                f"Unit {self.unit.data.uid} is missing radios: "
                f"tx={sorted(missing_txids)}, rx={sorted(missing_rxids)}"
            )

        for component in self.components.values():
            component.validate()

    def start(self) -> None:
        """开始本 Unit 的组网；各协议自行维护入网、发现和周期发布。"""
        self.validate()
        for component in self.components.values():
            component.start()

    def reset(self) -> None:
        for component in self.components.values():
            component.reset()

    def get_state(self, protocol_type: ProtocolType) -> Enum | None:
        return self.components[protocol_type].state

    def transmit_duration(self, txid: int, payload: bytes) -> float:
        return self._transmitters[txid].get_transmit_duration(payload)

    def _get_component(self, protocol_type: ProtocolType) -> ProtocolComponent:
        component = self.components.get(protocol_type)
        if component is None:
            try:
                factory = self.component_factories[protocol_type]
            except KeyError as exc:
                raise ValueError(f"Unsupported protocol type: {protocol_type.name}") from exc
            schedule = self.unit.team_config.tdma.get(protocol_type)
            if protocol_type == ProtocolType.Link16 and schedule is not None:
                raise ValueError('Link16 uses link16.resources instead of a generic TDMA schedule')
            if protocol_type == ProtocolType.OLSRv2 and schedule is not None:
                raise ValueError('OLSRv2 control timing does not support generic TDMA')
            component = factory(self)
            if schedule is not None:
                component = FixedTDMAProtocolComponent(component, schedule)
            self.components[protocol_type] = component
        return component

    def add_transmitter(self, transmitter: RadioTransmitter) -> None:
        self._validate_device(transmitter, self.unit.data.txids, "transmitter")
        existing = self.tx_components.get(transmitter.id)
        if existing is not None:
            raise ValueError(f"Duplicate transmitter mapping: {transmitter.id}")
        component = self._get_component(transmitter.protocol_type)
        self._validate_paired_protocol(transmitter.id, component, True)
        self.tx_components[transmitter.id] = component
        self._transmitters[transmitter.id] = transmitter
        component.txids.add(transmitter.id)

    def add_receiver(self, receiver: RadioReceiver) -> None:
        self._validate_device(receiver, self.unit.data.rxids, "receiver")
        existing = self.rx_components.get(receiver.id)
        if existing is not None:
            raise ValueError(f"Duplicate receiver mapping: {receiver.id}")
        component = self._get_component(receiver.protocol_type)
        self._validate_paired_protocol(receiver.id, component, False)
        self.rx_components[receiver.id] = component
        component.rxids.add(receiver.id)

    def remove_transmitter(self, transmitter: RadioTransmitter) -> None:
        component = self.tx_components.pop(transmitter.id, None)
        self._transmitters.pop(transmitter.id, None)
        if component is not None:
            component.txids.discard(transmitter.id)

    def remove_receiver(self, receiver: RadioReceiver) -> None:
        component = self.rx_components.pop(receiver.id, None)
        if component is not None:
            component.rxids.discard(receiver.id)

    def send(
        self,
        message: Message,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        try:
            component = self.tx_components[txid]
        except KeyError as exc:
            raise KeyError(f"Unknown transmitter: {txid}") from exc
        component.schedule_message(message, txid, start_time, slot_end_time)

    def send_bytes(self, payload: bytes, txid: int, start_time: float) -> None:
        """协议内部已编码帧，经过设备的发送调度。"""
        self.tx_components[txid]._schedule_bytes(payload, txid, start_time)

    def receive(self, frame: ReceivedFrame) -> None:
        component = self.rx_components.get(frame.receive_rxid)
        if component is None:
            logging.warning(
                "%s 收到未知接收机 %s 的协议帧",
                self.unit.data.name,
                frame.receive_rxid,
            )
            return
        component.receive(frame)

    def send_to(
        self,
        message: Message,
        to_uids: Iterable[int],
        start_time: float,
        *,
        protocol_type: ProtocolType,
    ) -> None:
        """按目标选择本机发射机；消息寻址和中继转发须由所选协议实现。"""
        component = self.components[protocol_type]
        for txid in component.route(to_uids):
            self.send(message, txid, start_time)

    def schedule_frame(self, frame: ScheduledFrame) -> None:
        """立即提交帧，实际发射时间由 frame.start_time 的 HLA 时间戳指定。"""
        current_time = self.time
        lookahead = self.lookahead
        if frame.start_time < current_time + lookahead:
            raise ValueError(
                f"frame start time {frame.start_time} violates lookahead at {current_time}"
            )
        self._dispatch_frame(frame)

    def _dispatch_frame(self, frame: ScheduledFrame) -> None:
        transmitter = self._transmitters.get(frame.txid)
        if transmitter is None:
            raise KeyError(f"Unknown transmitter: {frame.txid}")
        signal = transmitter.get_signal(frame.payload)
        if frame.duration is not None and signal.duration != frame.duration:
            raise ValueError(f"transmitter {frame.txid} frame duration changed after TDMA reservation")
        if (
            frame.slot_end_time is not None
            and frame.start_time + signal.duration > frame.slot_end_time
        ):
            raise ValueError(
                f"frame on transmitter {frame.txid} exceeds slot end {frame.slot_end_time}"
            )
        self._send_signal(signal, frame.start_time)
        if frame.slot_end_time is not None:
            logging.debug(
                "[tdma] TX owner=%d txid=%d now=%.9f start=%.9f end=%.9f slot_end=%.9f bytes=%d",
                self.owner, frame.txid, self.time, frame.start_time,
                frame.start_time + signal.duration, frame.slot_end_time, len(frame.payload),
            )

    def deliver_message(self, message: Message, frame: ReceivedFrame) -> None:
        handler = self._message_handlers.get(message.message_type)
        if handler is None:
            logging.warning(
                "%s 没有 %s 消息处理器",
                self.unit.data.name,
                message.message_type.name,
            )
            return
        handler(message, frame)

    def _validate_device(
        self,
        device: RadioTransmitter | RadioReceiver,
        radio_ids: list[int],
        kind: str,
    ) -> None:
        if device.host_uid != self.unit.data.uid:
            raise ValueError(f"{kind} {device.id} does not belong to unit {self.unit.data.uid}")
        if device.id not in radio_ids:
            raise ValueError(f"{kind} {device.id} is not declared by unit {self.unit.data.uid}")

    def _validate_paired_protocol(
        self,
        radio_id: int,
        component: ProtocolComponent,
        is_transmitter: bool,
    ) -> None:
        own_ids = self.unit.data.txids if is_transmitter else self.unit.data.rxids
        peer_ids = self.unit.data.rxids if is_transmitter else self.unit.data.txids
        index = own_ids.index(radio_id)
        if index >= len(peer_ids):
            return
        peer_map = self.rx_components if is_transmitter else self.tx_components
        peer_component = peer_map.get(peer_ids[index])
        if peer_component is not None and peer_component.protocol_type != component.protocol_type:
            raise ValueError(
                f"TX/RX protocol mismatch at unit {self.unit.data.uid}, index {index}"
            )
