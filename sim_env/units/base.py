from pydantic import Field, ConfigDict
from typing import Annotated, Optional, List

from ..base import Team, ProtocolType
from ..utils import NamedEnumMixin
from hla import (
    HLAObject,
    HLAObjectClassMetaField,
    HLAAttributeMetaField,
    HLAinteger32BE,
    HLAunicodeString,
    HLAIntEnumDataType,
    HLAvariableArray
)
from ..mobility import Pose
from ..radios import Antenna, AntennaManager

class UnitType(NamedEnumMixin, HLAIntEnumDataType):
    """单元类型枚举"""
    BASE = 1
    COMM = 2
    JAM = 3
    RECON = 4
    STRIKE = 5
    COMMAND = 6

class UnitState(NamedEnumMixin, HLAIntEnumDataType):
    """单元状态枚举"""
    IDLE = 0
    MOVING = 1
    RTB = 2
    EXECUTING = 3
    DESTROYED = 4

Antennas = HLAvariableArray[Antenna]
Antennas._container_type = AntennaManager

class UnitData(HLAObject, meta_field=HLAObjectClassMetaField()):
    uid: Annotated[int, HLAAttributeMetaField(
        HLAinteger32BE,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点ID"
    )]
    name: Annotated[Optional[str], HLAAttributeMetaField(
        HLAunicodeString,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点名称"
    )] = Field(default=None)
    team: Annotated[Team, HLAAttributeMetaField(
        Team,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点所属队伍"
    )]
    type: Annotated[UnitType, HLAAttributeMetaField(
        UnitType,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点类型"
    )] = Field(default=UnitType.BASE)
    state: Annotated[UnitState, HLAAttributeMetaField(
        UnitState,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点状态"
    )] = Field(default=UnitState.IDLE)
    protocol_type: Annotated[ProtocolType, HLAAttributeMetaField(
        HLAinteger32BE,
        order="Receive",
        semantics="链路协议类型"
    )] = Field(default=ProtocolType.BASE)
    pose: Annotated[Pose, HLAAttributeMetaField(
        Pose,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点位置姿态"
    )]
    target: Annotated[Optional[Pose], HLAAttributeMetaField(
        Pose,
        # transportation="HLAbestEffort",
        order="Receive",
        semantics="节点目标"
    )] = Field(default=None)
    antennas: Annotated[AntennaManager, HLAAttributeMetaField(
        Antennas,
        order="Receive",
        semantics="节点天线"
    )] = Field(default_factory=list)
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)


    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.target is None:
            self.target = self.pose.model_copy()
        if self.name is None:
            self.name = f"{self.team.name[0]}_{self.type.name}_{self.uid}"

    @property
    def alive(self) -> bool:
        return self.state != UnitState.DESTROYED
    