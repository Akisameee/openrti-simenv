from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
import logging
from typing import TYPE_CHECKING, Callable, Iterable

from ..common import ProtocolType
from ..messages import Message
from ..runtime.scheduler import EventHandle, LogicalTimeScheduler
from .clock import ProtocolClock
from .packet import FastPacket

if TYPE_CHECKING:
    from ..units import BaseUnit


logger = logging.getLogger(__name__)
FramePayload = bytes | Callable[[float], bytes]


@dataclass(frozen=True, slots=True)
class ScheduledFrame:
    """已编码帧；start_time 与 slot_end_time 使用 RTI 时间。"""

    start_time: float
    txid: int
    payload: bytes
    slot_end_time: float | None = None
    duration: float | None = None


@dataclass(frozen=True, slots=True)
class ReceivedFrame:
    receive_time: float
    from_uid: int
    from_txid: int
    receive_uid: int
    receive_rxid: int
    payload: bytes


class ProtocolContext:
    def __init__(
        self,
        time_provider: Callable[[], float],
        lookahead_provider: Callable[[], float],
        scheduler: LogicalTimeScheduler,
        unit: "BaseUnit",
        clock: ProtocolClock,
        message_sender: Callable[[Message, int, float], None],
        frame_sender: Callable[[FramePayload, int, float], None],
        frame_scheduler: Callable[[ScheduledFrame], None],
        message_deliverer: Callable[[Message, ReceivedFrame], None],
    ) -> None:
        self._time_provider = time_provider
        self._lookahead_provider = lookahead_provider
        self._scheduler = scheduler
        self.unit = unit
        self.clock = clock
        self._message_sender = message_sender
        self._frame_sender = frame_sender
        self._frame_scheduler = frame_scheduler
        self._message_deliverer = message_deliverer

    @property
    def time(self) -> float:
        return self._time_provider()

    @property
    def lookahead(self) -> float:
        return self._lookahead_provider()

    @property
    def owner(self) -> int:
        return self.unit.data.uid

    def send_message(self, message: Message, txid: int, start_time: float) -> None:
        self._message_sender(message, txid, start_time)

    def send_frame(self, payload: FramePayload, txid: int, start_time: float) -> None:
        """原生帧经过设备所属组件调度；编码器接收最终 RTI 发送时刻。"""
        self._frame_sender(payload, txid, start_time)

    def schedule_frame(self, frame: ScheduledFrame) -> None:
        """立即提交帧，实际发射时间由 frame.start_time 的 HLA 时间戳指定。"""
        self._frame_scheduler(frame)

    def call_at(
        self,
        time: float,
        callback: Callable[[], None],
        *,
        priority: int = 0,
    ) -> EventHandle:
        return self._scheduler.call_at(
            time,
            callback,
            priority=priority,
            owner=self.owner,
        )

    def call_every(
        self,
        interval: float,
        callback: Callable[[], None],
        *,
        start_time: float,
        priority: int = 0,
    ) -> EventHandle:
        return self._scheduler.call_every(
            interval,
            callback,
            start_time=start_time,
            priority=priority,
            owner=self.owner,
        )

    def cancel(self, handle: EventHandle) -> bool:
        return self._scheduler.cancel(handle)

    def deliver_message(self, message: Message, frame: ReceivedFrame) -> None:
        self._message_deliverer(message, frame)


class ProtocolComponent(ABC):
    def __init__(
        self,
        protocol_type: ProtocolType,
        context: ProtocolContext,
        *,
        initial_state: Enum | None = None,
    ) -> None:
        self.protocol_type = protocol_type
        self.context = context
        self.txids: set[int] = set()
        self.rxids: set[int] = set()
        self._state = initial_state

    @property
    def state(self) -> Enum | None:
        """协议自定义状态；未定义状态机的组件返回 None。"""
        return self._state

    def _set_state(self, state: Enum) -> None:
        if self._state is None or type(state) is not type(self._state):
            raise TypeError('state must use the component\'s initial enum type')
        old_state = self._state
        if state is old_state:
            return
        self._state = state
        logger.info(
            '[protocol] STATE owner=%d protocol=%s time=%.9f %s -> %s',
            self.context.owner, self.protocol_type.name, self.context.time,
            old_state.name, state.name,
        )
        self._on_state_changed(old_state, state)

    def _on_state_changed(self, old_state: Enum, new_state: Enum) -> None:
        pass

    def validate(self) -> None:
        pass

    def start(self) -> None:
        pass

    def reset(self) -> None:
        pass

    def route(self, to_uids: Iterable[int]) -> Iterable[int]:
        raise NotImplementedError(f'{self.protocol_type.name} does not implement routing')

    def validate_send(self, message: Message, txid: int) -> None:
        if txid not in self.txids:
            raise ValueError(f"transmitter {txid} is not assigned to {self.protocol_type.name}")

    def schedule_message(
        self,
        message: Message,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        self.validate_send(message, txid)
        payload = self.encode(message)
        if payload is None:
            return
        self.context.schedule_frame(ScheduledFrame(
            start_time=start_time,
            txid=txid,
            payload=payload,
            slot_end_time=slot_end_time,
        ))

    def receive(self, frame: ReceivedFrame) -> None:
        if frame.receive_rxid not in self.rxids:
            raise ValueError(
                f"receiver {frame.receive_rxid} is not assigned to {self.protocol_type.name}"
            )
        message = self.decode(frame.payload)
        if message is not None:
            self.context.deliver_message(message, frame)

    def schedule_frame(
        self,
        payload: FramePayload,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        if txid not in self.txids:
            raise ValueError(f"transmitter {txid} is not assigned to {self.protocol_type.name}")
        self.context.schedule_frame(ScheduledFrame(
            start_time=start_time, txid=txid,
            payload=payload(start_time) if callable(payload) else payload,
            slot_end_time=slot_end_time,
        ))

    @abstractmethod
    def encode(self, message: Message) -> bytes | None:
        """返回 None 表示丢弃消息，不创建或预约无线帧。"""
        raise NotImplementedError

    @abstractmethod
    def decode(self, payload: bytes) -> Message | None:
        """返回 None 表示该帧不产生可交付的业务消息。"""
        raise NotImplementedError
