from enum import Enum
from typing import Annotated, Optional
from pydantic import Field

from ..base import Team
from ..utils import NamedEnum, FastBaseModel
from ..hla import FOMRegistry, FOMAttribute, HLAinteger32BE
from ..mobility import Pose

class UnitType(NamedEnum):
    """单元类型枚举"""
    BASE = 1
    COMM = 2
    JAM = 3
    RECON = 4
    STRIKE = 5
    COMMAND = 6

class UnitState(NamedEnum):
    """单元状态枚举"""
    IDLE = 0
    MOVING = 1
    FORCE_MOVING = 2
    RTB = 3
    EXECUTING = 4
    DESTROYED = 5


@FOMRegistry.register_object()
class UnitData(FastBaseModel):
    uid: Annotated[int, FOMAttribute(HLAinteger32BE, sementics="节点ID")]
    name: Annotated[str, FOMAttribute(HLAinteger32BE, sementics="节点名称")]
    team: Annotated[Team, FOMAttribute(HLAinteger32BE, sementics="节点所属队伍")]
    type: Annotated[UnitType, FOMAttribute(HLAinteger32BE)] = Field(default=UnitType.BASE, description="节点类型")
    state: Annotated[UnitState, FOMAttribute(HLAinteger32BE)] = Field(default=UnitState.IDLE, description="节点状态")
    pose: Annotated[Pose, FOMAttribute(HLAinteger32BE, sementics="节点位置姿态")]
    target: Annotated[Optional[Pose], FOMAttribute(HLAinteger32BE)] = Field(default=None, description="节点目标")
    