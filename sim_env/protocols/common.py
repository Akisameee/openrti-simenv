from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
import logging
from typing import TYPE_CHECKING, Iterable

from ..common import ProtocolType
from ..messages import Message
from .packet import FastPacket

if TYPE_CHECKING:
    from .manager import ProtocolManager


logger = logging.getLogger(__name__)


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


class ProtocolComponent(ABC):
    def __init__(
        self,
        manager: "ProtocolManager",
        *,
        initial_state: Enum | None = None,
    ) -> None:
        self.manager = manager
        self.txids: set[int] = set()
        self.rxids: set[int] = set()
        self._state = initial_state

    @property
    @abstractmethod
    def protocol_type(self) -> ProtocolType:
        raise NotImplementedError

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
            self.manager.owner, self.protocol_type.name, self.manager.time,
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
        self._schedule_bytes(payload, txid, start_time, slot_end_time)

    def _schedule_bytes(
        self, payload: bytes, txid: int, start_time: float, slot_end_time: float | None = None,
    ) -> None:
        if txid not in self.txids:
            raise ValueError(f'transmitter {txid} is not assigned to {self.protocol_type.name}')
        self.manager.schedule_frame(ScheduledFrame(
            start_time=start_time,
            txid=txid,
            payload=payload,
            slot_end_time=slot_end_time,
        ))

    @abstractmethod
    def receive(self, frame: ReceivedFrame) -> None:
        """使用协议 Codec 解码，处理协议行为并按需交付应用消息。"""
        raise NotImplementedError

    @abstractmethod
    def encode(self, message: Message) -> bytes | None:
        """返回 None 表示丢弃消息，不创建或预约无线帧。"""
        raise NotImplementedError
