from pydantic import Field, ConfigDict
from typing import Annotated, List, Optional

from ..common import Team, ProtocolType
from ..utils import NamedEnumMixin
from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAinteger32BE,
    HLAunicodeString,
    HLAIntEnumDataType,
    HLAvariableArray
)
from ..mobility import Pose

class UnitType(NamedEnumMixin, HLAIntEnumDataType):
    """单元类型枚举"""
    Base = 1
    Comm = 2
    Jam = 3
    Recon = 4
    Strike = 5
    Command = 6

class UnitState(NamedEnumMixin, HLAIntEnumDataType):
    """单元状态枚举"""
    Idle = 0
    Moving = 1
    RTB = 2
    Executing = 3
    Destroyed = 4

RadioIds = HLAvariableArray[HLAinteger32BE]

class UnitData(HLAObject, meta_field=HLAObjectClassAnnotation()):
    uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="节点ID"
    )]
    name: Annotated[Optional[str], HLAAttributeAnnotation(
        HLAunicodeString,
        order="Receive",
        semantics="节点名称"
    )] = Field(default=None)
    team: Annotated[Team, HLAAttributeAnnotation(
        Team,
        order="Receive",
        semantics="节点所属队伍"
    )]
    type: Annotated[UnitType, HLAAttributeAnnotation(
        UnitType,
        order="Receive",
        semantics="节点类型"
    )] = Field(default=UnitType.Base)
    state: Annotated[UnitState, HLAAttributeAnnotation(
        UnitState,
        order="Receive",
        semantics="节点状态"
    )] = Field(default=UnitState.Idle)
    protocol_type: Annotated[ProtocolType, HLAAttributeAnnotation(
        ProtocolType,
        order="Receive",
        semantics="链路协议类型"
    )] = Field(default=ProtocolType.Base)
    pose: Annotated[Pose, HLAAttributeAnnotation(
        Pose,
        order="Receive",
        semantics="节点位置姿态"
    )]
    target: Annotated[Optional[Pose], HLAAttributeAnnotation(
        Pose,
        order="Receive",
        semantics="节点目标"
    )] = Field(default=None)
    txids: Annotated[List[int], HLAAttributeAnnotation(
        RadioIds,
        order="Receive",
        semantics="节点发射机 ID"
    )] = Field(default_factory=list)
    rxids: Annotated[List[int], HLAAttributeAnnotation(
        RadioIds,
        order="Receive",
        semantics="节点接收机 ID"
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
        return self.state != UnitState.Destroyed
