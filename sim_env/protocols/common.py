from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

from ..common import ProtocolType
from ..messages import Message
from ..runtime.scheduler import EventHandle, LogicalTimeScheduler
from .packet import FastPacket


@dataclass(frozen=True, slots=True)
class ScheduledFrame:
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
        owner: int,
        frame_scheduler: Callable[[ScheduledFrame], None],
        message_deliverer: Callable[[Message, ReceivedFrame], None],
    ) -> None:
        self._time_provider = time_provider
        self._lookahead_provider = lookahead_provider
        self._scheduler = scheduler
        self._owner = owner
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
        return self._owner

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
            owner=self._owner,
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
            owner=self._owner,
        )

    def cancel(self, handle: EventHandle) -> bool:
        return self._scheduler.cancel(handle)

    def deliver_message(self, message: Message, frame: ReceivedFrame) -> None:
        self._message_deliverer(message, frame)


class ProtocolComponent(ABC):
    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        self.protocol_type = protocol_type
        self.context = context
        self.txids: set[int] = set()
        self.rxids: set[int] = set()

    def validate(self) -> None:
        pass

    def reset(self) -> None:
        pass

    def schedule_message(
        self,
        message: Message,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        if txid not in self.txids:
            raise ValueError(f"transmitter {txid} is not assigned to {self.protocol_type.name}")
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

    @abstractmethod
    def encode(self, message: Message) -> bytes | None:
        """返回 None 表示丢弃消息，不创建或预约无线帧。"""
        raise NotImplementedError

    @abstractmethod
    def decode(self, payload: bytes) -> Message | None:
        """返回 None 表示该帧不产生可交付的业务消息。"""
        raise NotImplementedError
