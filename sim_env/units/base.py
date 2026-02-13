from enum import Enum
from typing import Annotated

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
    uid: Annotated[int, FOMAttribute("Static", "Divest")]
    team: Annotated[Team, FOMAttribute("Static", "Divest")]
    type: Annotated[UnitType, FOMAttribute("Static", "Divest")]
    state: Annotated[UnitState, FOMAttribute("Static", "Divest")]
    pose: Annotated[Pose, FOMAttribute("Static", "Divest")]
    target: Annotated[Pose, FOMAttribute("Static", "Divest")]
    