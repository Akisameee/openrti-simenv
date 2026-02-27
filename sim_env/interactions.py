from rti1516e import (
    ObjectInstanceHandle,
    InteractionClassHandle,
    ParameterHandle,
    MessageRetractionHandle
)
import logging
from typing import TYPE_CHECKING, Dict, Annotated, Set, List, Protocol, runtime_checkable
if TYPE_CHECKING:
    from .units import BaseUnit

from hla import (
    HLAFederate,
    HLAInteraction,
    HLAInteractionClassMetaField,
    HLAParameterMetaField,
    HLAfloat64BE,
    HLAinteger32BE,
    HLAvariableArray
)
from .mobility import Pose, Position

@runtime_checkable
class UnitDataFederateProtocol(Protocol):
    units: Dict[int, "BaseUnit"]


class SetWayponitRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="Receive")):
    uids: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterMetaField(Position)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.set_force_waypoint(instance.waypoint)
                logging.info(f"节点: {uid}, 设置路径点: {instance.waypoint}")