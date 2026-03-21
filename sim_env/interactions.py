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
    from .links import Link, LinkHandler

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
    links: "LinkHandler"


class HeartbeatRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    antenna_idx: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    neighbors: Annotated[List[int], HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: LinkFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        for link in federate.links.uid_map[instance.from_uid]:
            if link.data.from_uid == instance.from_uid: link.transmit(instance, False)
            elif link.data.to_uid == instance.from_uid: link.transmit(instance, True)


class ReceiveHeartbeatRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    to_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    antenna_idx: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    neighbors: Annotated[List[int], HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        for unit in federate.units.values():
            if unit.data.uid == instance.to_uid: unit.on_receive_heartbeat(instance)


class TransmitRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    to_uids: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    cast_type: Annotated[CastType, HLAParameterMetaField(CastType)]
    transmitter_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    next_hops: Annotated[List[int], HLAParameterMetaField(HLAvariableArray[HLAinteger32BE])]
    antenna_idx: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: LinkFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        if instance.message_type == MessageType.HEARTBEAT:
            for link in federate.links.uid_map[instance.from_uid]:
                if link.data.from_uid == instance.from_uid: link.transmit(instance, False)
                elif link.data.to_uid == instance.from_uid: link.transmit(instance, True)
        else:
            for link in federate.links.uid_map[instance.transmitter_uid]:
                if link.data.to_uid in instance.next_hops and link.data.from_uid == instance.transmitter_uid:
                    link.transmit(instance, False)
                if link.data.from_uid in instance.next_hops and link.data.to_uid == instance.transmitter_uid:
                    link.transmit(instance, True)


class ReceiveTransmitRequestRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="TimeStamp")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    to_uid: Annotated[int, HLAParameterMetaField(HLAinteger32BE)]
    cast_type: Annotated[CastType, HLAParameterMetaField(CastType)]
    message_type: Annotated[MessageType, HLAParameterMetaField(MessageType)]
    payload: Annotated[bytes, HLAParameterMetaField(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        if instance.message_type == MessageType.HEARTBEAT:
            unit = federate.units.get(instance.to_uid)
            if unit: unit.on_receive_heartbeat(instance)
        else:
            unit = federate.units.get(instance.to_uid)
            if unit: unit.on_receive_packet(instance)