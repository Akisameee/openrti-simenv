from pydantic import Field, ConfigDict
from typing import Annotated, Dict, List, Optional, Tuple

from rti1516e import AttributeHandle
from ..base import Team, ProtocolType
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
from ..radios import Antenna, ensure_antenna_indices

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
    )] = Field(default=UnitType.BASE)
    state: Annotated[UnitState, HLAAttributeAnnotation(
        UnitState,
        order="Receive",
        semantics="节点状态"
    )] = Field(default=UnitState.IDLE)
    protocol_type: Annotated[ProtocolType, HLAAttributeAnnotation(
        ProtocolType,
        order="Receive",
        semantics="链路协议类型"
    )] = Field(default=ProtocolType.BASE)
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
    antennas: Annotated[List[Antenna], HLAAttributeAnnotation(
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
        ensure_antenna_indices(self.antennas)
        self._antenna_channel_updates: List[Tuple[Antenna, Antenna]] = []

    @property
    def alive(self) -> bool:
        return self.state != UnitState.DESTROYED

    @property
    def antenna_channel_updates(self) -> List[Tuple[Antenna, Antenna]]:
        return getattr(self, "_antenna_channel_updates", [])

    @staticmethod
    def _diff_antenna_channels(
        old_antennas: List[Antenna],
        new_antennas: List[Antenna],
    ) -> List[Tuple[Antenna, Antenna]]:
        updates: List[Tuple[Antenna, Antenna]] = []
        for old_antenna, new_antenna in zip(old_antennas, new_antennas):
            if (
                old_antenna.target_uid != new_antenna.target_uid
                or old_antenna.freq_band != new_antenna.freq_band
            ):
                updates.append((old_antenna, new_antenna))
        return updates

    def decode(self, attribute_values: Dict[AttributeHandle, bytes]) -> None:
        self._antenna_channel_updates = []
        for attr_handle, b in attribute_values.items():
            attr_name = self._handles_to_attrs.get(attr_handle)
            if attr_name is None:
                continue
            if attr_name != "antennas":
                self._decode_attr(attr_name, b)
                continue

            old_antennas = getattr(self, "antennas", []) or []
            antennas = Antennas.decode(b)
            ensure_antenna_indices(antennas)
            self._antenna_channel_updates = self._diff_antenna_channels(
                old_antennas,
                antennas,
            )
            self.set_attr_fast("antennas", antennas)
