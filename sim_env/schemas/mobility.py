from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from sim_env.mobility import Position


class WaypointRequest(BaseModel):
    uids: list[int] = Field(description="目标节点 UID 列表")
    waypoint: Position = Field(description="目标路径点")

    @field_validator("uids")
    @classmethod
    def validate_uids(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("uids must not be empty")
        return value


class SetWaypointRequest(WaypointRequest):
    pass


class AddWaypointRequest(WaypointRequest):
    pass
