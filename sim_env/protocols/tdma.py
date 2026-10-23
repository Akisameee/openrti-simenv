import logging
import math
from enum import Enum
from typing import Annotated, Callable, Iterable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..messages import Message
from .clock import ProtocolClock
from .common import FramePayload, ProtocolComponent, ReceivedFrame, ScheduledFrame


logger = logging.getLogger(__name__)


class FixedTDMASchedule(BaseModel):
    """终端本地时钟上的固定循环时隙表。"""

    epoch: float = Field(0.0, ge=0.0, allow_inf_nan=False)
    slot_duration: float = Field(gt=0.0, allow_inf_nan=False)
    slots: list[Annotated[int, Field(ge=0, strict=True)] | None] = Field(min_length=1)
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_owners(self) -> "FixedTDMASchedule":
        if all(owner is None for owner in self.slots):
            raise ValueError("TDMA schedule must assign at least one slot")
        return self

    @property
    def period(self) -> float:
        return len(self.slots) * self.slot_duration

    def slot_start(self, index: int) -> float:
        return self.epoch + index * self.slot_duration


class FixedTDMAProtocolComponent(ProtocolComponent):
    """固定时隙介质访问；载荷编码继续交给被包装的协议组件。"""

    def __init__(
        self,
        codec: ProtocolComponent,
        schedule: FixedTDMASchedule,
        owner: int,
        transmit_duration: Callable[[int, bytes], float],
        clock: ProtocolClock,
    ) -> None:
        super().__init__(codec.protocol_type, codec.context)
        self.codec = codec
        self.txids = codec.txids
        self.rxids = codec.rxids
        self.schedule = schedule
        self.owner = owner
        self.clock = clock
        self._transmit_duration = transmit_duration
        self._owned_slots = [i for i, uid in enumerate(schedule.slots) if uid == owner]
        # 已提交发射的 RTI 结束时刻；校时不能改变这些预约。
        self._cursor: float | None = None

    @property
    def state(self) -> Enum | None:
        return self.codec.state

    def encode(self, message: Message) -> bytes | None:
        return self.codec.encode(message)

    def decode(self, payload: bytes) -> Message | None:
        return self.codec.decode(payload)

    def start(self) -> None:
        self.codec.start()

    def receive(self, frame: ReceivedFrame) -> None:
        self.codec.receive(frame)

    def route(self, to_uids: Iterable[int]) -> Iterable[int]:
        return self.codec.route(to_uids)

    def validate(self) -> None:
        self.codec.validate()
        if self.txids and not self._owned_slots:
            raise ValueError(f"TDMA {self.protocol_type.name}: unit {self.owner} has no slots")

    def validate_send(self, message: Message, txid: int) -> None:
        self.codec.validate_send(message, txid)

    def reset(self) -> None:
        self.codec.reset()
        # 已提交的未来交互不会随本地调度取消，恢复后仍须避开已预约区间。
        logger.debug(
            "[tdma] RESET owner=%d reserved_until=%s",
            self.owner, self._cursor,
        )

    def _duration(self, txid: int, payload: bytes) -> float:
        duration = self._transmit_duration(txid, payload)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError(f"TDMA transmitter {txid} has invalid frame duration {duration}")
        if duration > self.schedule.slot_duration:
            raise ValueError(
                f"TDMA transmitter {txid}: frame duration {duration} exceeds "
                f"slot duration {self.schedule.slot_duration}"
            )
        return duration

    def schedule_message(
        self,
        message: Message,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        """start_time 是 RTI 最早发送时刻；按本地时钟选槽后立即提交。"""
        self.validate_send(message, txid)
        self._validate_timing(start_time, slot_end_time)
        payload = self.encode(message)
        if payload is not None:
            self._schedule_payload(payload, txid, start_time)

    def schedule_frame(
        self,
        payload: FramePayload,
        txid: int,
        start_time: float,
        slot_end_time: float | None = None,
    ) -> None:
        if txid not in self.txids:
            raise ValueError(f"transmitter {txid} is not assigned to {self.protocol_type.name}")
        self._validate_timing(start_time, slot_end_time)
        self._schedule_payload(payload, txid, start_time)

    def _validate_timing(self, start_time: float, slot_end_time: float | None) -> None:
        self.validate()
        if not math.isfinite(start_time):
            raise ValueError("TDMA start_time must be finite")
        if slot_end_time is not None:
            raise ValueError("TDMA slot_end_time is determined by its fixed schedule")

    def _schedule_payload(self, payload: FramePayload, txid: int, start_time: float) -> None:
        earliest = max(start_time, self.context.time + self.context.lookahead)
        preview = payload(earliest) if callable(payload) else payload
        duration = self._duration(txid, preview)
        index, transmit_start = self._find_slot(earliest, duration)
        encoded = payload(transmit_start) if callable(payload) else preview
        if len(encoded) != len(preview):
            raise ValueError('frame encoder must preserve payload length after TDMA reservation')
        transmit_end = transmit_start + duration
        slot_end = self.clock.to_sim(self.schedule.slot_start(index + 1))
        logger.debug(
            "[tdma] RESERVE owner=%d slot=%d txid=%d now=%.9f local=%.9f earliest=%.9f "
            "start=%.9f end=%.9f slot_end=%.9f bytes=%d",
            self.owner, index, txid, self.context.time, self.clock.time, earliest,
            transmit_start, transmit_end, slot_end, len(encoded),
        )
        self.context.schedule_frame(ScheduledFrame(
            start_time=transmit_start,
            txid=txid,
            payload=encoded,
            slot_end_time=slot_end,
            duration=duration,
        ))
        self._cursor = transmit_end

    def _find_slot(self, earliest: float, duration: float) -> tuple[int, float]:
        n_slots = len(self.schedule.slots)
        earliest_slot = self.context.time + self.context.lookahead
        if self._cursor is not None:
            earliest = max(earliest, self._cursor)
        cycle = max(
            0,
            math.floor((self.clock.to_local(earliest) - self.schedule.epoch) / self.schedule.period),
        )
        while True:
            for offset in self._owned_slots:
                index = cycle * n_slots + offset
                start = self.clock.to_sim(self.schedule.slot_start(index))
                end = self.clock.to_sim(self.schedule.slot_start(index + 1))
                # 保留准备截止规则；晚到消息不能填充已经越过截止的时隙。
                if start < earliest_slot:
                    continue
                # 只允许在包含已有预约游标的槽内继续打包。
                if start < earliest and (self._cursor is None or not start <= self._cursor < end):
                    continue
                transmit_start = max(start, earliest)
                if transmit_start + duration <= end:
                    return index, transmit_start
            cycle += 1
