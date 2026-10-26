from math import gcd
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Link16Resource(BaseModel):
    """预配置专用发送时隙块。"""

    tx_uid: int = Field(ge=0, lt=1 << 15, strict=True)
    npg: int = Field(ge=1, le=511, strict=True)
    # 首期只支持同一 Net，避免将编号不同误当成物理上完全隔离。
    net: int = Field(0, ge=0, le=0, strict=True)
    slot_set: Literal['A', 'B', 'C']
    index: int = Field(ge=0, lt=32768, strict=True)
    rrn: int = Field(ge=0, le=15, strict=True)
    word_capacity: Literal[3, 6, 12] = 3
    model_config = ConfigDict(extra='forbid', frozen=True)

    @property
    def period_slots(self) -> int:
        return 3 * (1 << (15 - self.rrn))

    @property
    def phase_slot(self) -> int:
        # 同一块的相位按整个 epoch 均匀循环解释，不额外限制 Index 到一帧。
        return (3 * self.index + 'ABC'.index(self.slot_set)) % self.period_slots

    @property
    def period(self) -> float:
        return self.period_slots / 128


class Link16NetworkConfig(BaseModel):
    """单电台终端、Net 0 的固定网络计划；不是真实终端 NDL 文件格式。"""

    ntr_uid: int = Field(ge=0, lt=1 << 15, strict=True)
    radio_index: int = Field(0, ge=0, strict=True)
    time_origin: float = Field(0.0, ge=0, allow_inf_nan=False)
    resources: list[Link16Resource] = Field(min_length=1)
    participant_timeout: float = Field(60.0, gt=0, allow_inf_nan=False)
    model_config = ConfigDict(extra='forbid')

    @model_validator(mode='after')
    def validate_resources(self) -> 'Link16NetworkConfig':
        entries = [resource for resource in self.resources if resource.npg == 1]
        if len(entries) != 1 or entries[0].tx_uid != self.ntr_uid:
            raise ValueError('Link16 NTR requires exactly one NPG 1 entry resource')
        for index, resource in enumerate(self.resources):
            for other in self.resources[:index]:
                if (resource.phase_slot - other.phase_slot) % gcd(
                    resource.period_slots, other.period_slots,
                ) == 0:
                    raise ValueError(
                        f'Link16 dedicated resources overlap: '
                        f'{other.tx_uid}/NPG {other.npg} and {resource.tx_uid}/NPG {resource.npg}'
                    )
        return self
