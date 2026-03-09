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
    from .links import Link

from hla import (
    HLAFederate,
    HLAInteraction,
    HLAInteractionClassMetaField,
    HLAParameterMetaField,
    HLAfloat64BE,
    HLAinteger32BE,
    HLAbyte,
    HLAvariableArray
)
from .mobility import Pose, Position
from .base import CastType
from .messages import MessageType

@runtime_checkable
class RunningFederateProtocol(Protocol):
    terminated: bool

class TerminationEvent(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    @classmethod
    def on_receive(cls, federate: RunningFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        federate.terminated = True
        logging.info("联邦终止运行")


@runtime_checkable
class UnitDataFederateProtocol(Protocol):
    units: Dict[int, "BaseUnit"]

class SetWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="Receive")):
    uids: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterMetaField(Position)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        uids: List[int] = []
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.set_waypoint(instance.waypoint)
                uids.append(uid)
        if uids: logging.info(f"设置路径点: {uids} -> {instance.waypoint}")

class AddWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="Receive")):
    uids: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterMetaField(Position)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        uids: List[int] = []
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.add_waypoint(instance.waypoint)
        if uids: logging.info(f"添加路径点: {uids} -> {instance.waypoint}")


class LinkFederateProtocol(Protocol):
    links: Dict[int, "Link"]


class HeartbeatRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    antenna_idx: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: LinkFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        for link in federate.links.values():
            if link.data.from_uid == instance.from_uid: link.transmit(instance, False)
            elif link.data.to_uid == instance.from_uid: link.transmit(instance, True)


class TransmissionRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    to_uids: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    antenna_idx: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    next_hop: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    cast_type: Annotated[CastType, HLAParameterMetaField(CastType)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        # print(instance)


class ReceiveRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    to_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    cast_type: Annotated[CastType, HLAParameterMetaField(CastType)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: RunningFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        logging.info(f"接收到: {instance}")