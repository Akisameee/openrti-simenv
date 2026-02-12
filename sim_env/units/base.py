from enum import Enum
from typing import Annotated

from ..utils import NamedEnum, BaseModelMixin
from ..hla import register_fom, FOMAttribute

class UnitType(NamedEnum):
    """单元类型枚举"""
    BASE = "base"
    COMM = "comm"
    JAM = "jam"
    RECON = "recon"
    STRIKE = "strike"
    COMMAND = "command"

class UnitState(NamedEnum):
    """单元状态枚举"""
    IDLE = "idle"
    MOVING = "moving"
    FORCE_MOVING = "force_moving"
    RTB = "rtb"
    EXECUTING = "executing"
    DESTROYED = "destroyed"

class ModulationType(Enum):
    """调制类型枚举"""
    QAM4 = "QAM4"
    BPSK = "BPSK"
    QPSK = "QPSK"
    ASK4 = "4ASK"
    OOK = "OOK"
    FSK2 = "2FSK"
    FSK4 = "4FSK"


@register_fom(fom_type="object")
class UnitData(BaseModelMixin):
    uid: Annotated[int, FOMAttribute("Static", "Divest")]
    