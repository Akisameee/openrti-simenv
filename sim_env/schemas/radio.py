from __future__ import annotations

from pydantic import BaseModel, Field

from sim_env.radios import FrequencyBand
from sim_env.radios.common import ModulationType
from .common import Payload


class EmitSignalRequest(BaseModel):
    duration: float = Field(gt=0.0, description="信号持续时间")
    from_uid: int = Field(description="发射节点 UID")
    from_txid: int = Field(description="发射机 ID")
    freq_band: FrequencyBand = Field(description="信号频段")
    modulation_type: ModulationType = Field(description="调制方式")
    payload: Payload = Field(description="信号载荷")
    start_time: float | None = Field(None, ge=0.0, description="信号发射时间，None 表示当前仿真时间")
