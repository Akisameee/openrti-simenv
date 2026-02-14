from enum import Enum
from typing import Annotated, Optional
from pydantic import Field

from ..base import Team
from ..utils import NamedEnum, FastBaseModel
from ..hla import FOMRegistry, FOMAttribute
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
    uid: Annotated[int, Field(description="节点ID"), FOMAttribute("Static", "Divest")]
    name: Annotated[str, Field(description="节点名称"), FOMAttribute("Static", "Divest")]
    team: Annotated[Team, Field(description="节点队伍"), FOMAttribute("Static", "Divest")]
    type: Annotated[UnitType, Field(default=UnitType.BASE, description="节点类型"), FOMAttribute("Static", "Divest")]
    state: Annotated[UnitState, Field(default=UnitState.IDLE, description="节点状态"), FOMAttribute("Static", "Divest")]
    pose: Annotated[Pose, Field(description="节点位置姿态"), FOMAttribute("Static", "Divest")]
    target: Annotated[Optional[Pose], Field(default=None, description="节点目标"), FOMAttribute("Static", "Divest")]
    