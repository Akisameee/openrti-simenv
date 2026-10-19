import logging
import math
from enum import Enum
from typing import Annotated, Callable, Iterable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..messages import Message
from .common import ProtocolComponent, ReceivedFrame, ScheduledFrame


logger = logging.getLogger(__name__)


class FixedTDMASchedule(BaseModel):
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
    ) -> None:
        super().__init__(codec.protocol_type, codec.context)
        self.codec = codec
        self.txids = codec.txids
        self.rxids = codec.rxids
        self.schedule = schedule
        self.owner = owner
        self._transmit_duration = transmit_duration
        self._owned_slots = [i for i, uid in enumerate(schedule.slots) if uid == owner]
        self._last_slot = -1
        self._cursor = 0.0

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
            "[tdma] RESET owner=%d slot=%d reserved_until=%.9f",
            self.owner, self._last_slot, self._cursor,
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
        self.validate_send(message, txid)
        self.validate()
        if not math.isfinite(start_time):
            raise ValueError("TDMA start_time must be finite")
        if slot_end_time is not None:
            raise ValueError("TDMA slot_end_time is determined by its fixed schedule")
        payload = self.encode(message)
        if payload is None:
            return
        duration = self._duration(txid, payload)
        earliest = max(start_time, self.context.time + self.context.lookahead)
        index, transmit_start = self._find_slot(earliest, duration)
        transmit_end = transmit_start + duration
        slot_end = self.schedule.slot_start(index + 1)
        logger.debug(
            "[tdma] RESERVE owner=%d slot=%d txid=%d now=%.9f earliest=%.9f "
            "start=%.9f end=%.9f slot_end=%.9f bytes=%d",
            self.owner, index, txid, self.context.time, earliest,
            transmit_start, transmit_end, slot_end, len(payload),
        )
        self.context.schedule_frame(ScheduledFrame(
            start_time=transmit_start,
            txid=txid,
            payload=payload,
            slot_end_time=slot_end,
            duration=duration,
        ))
        self._last_slot = index
        self._cursor = transmit_end

    def _find_slot(self, earliest: float, duration: float) -> tuple[int, float]:
        n_slots = len(self.schedule.slots)
        earliest_slot = self.context.time + self.context.lookahead
        cycle = max(
            0,
            math.floor((earliest - self.schedule.epoch) / self.schedule.period),
            self._last_slot // n_slots,
        )
        while True:
            for offset in self._owned_slots:
                index = cycle * n_slots + offset
                start = self.schedule.slot_start(index)
                # 保留准备截止规则；晚到消息不能填充已经越过截止的时隙。
                if index < self._last_slot or start < earliest_slot:
                    continue
                if index == self._last_slot:
                    transmit_start = max(self._cursor, earliest)
                else:
                    if start < earliest:
                        continue
                    transmit_start = start
                end = self.schedule.slot_start(index + 1)
                if transmit_start + duration <= end:
                    return index, transmit_start
            cycle += 1
