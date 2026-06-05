from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class PlayRequest(BaseModel):
    pass


class PauseRequest(BaseModel):
    pass


class TerminateRequest(BaseModel):
    pass


class SetSpeedLimitRequest(BaseModel):
    speed_limit: float | None = Field(None, description="仿真速度上限，None 表示无上限")

    @field_validator("speed_limit")
    @classmethod
    def validate_speed_limit(cls, value: float | None) -> float | None:
        if value is not None and value <= 0.0:
            raise ValueError("speed_limit must be positive or None")
        return value
