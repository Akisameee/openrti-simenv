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
    HLAInteractionClassAnnotation,
    HLAParameterAnnotation,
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


class TerminationEvent(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    @classmethod
    def on_receive(cls, federate: RunningFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        federate.terminated = True
        logging.info("联邦终止运行")


@runtime_checkable
class UnitDataFederateProtocol(Protocol):
    units: Dict[int, "BaseUnit"]


class SetWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]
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


class AddWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        uids: List[int] = []
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.add_waypoint(instance.waypoint)
                uids.append(uid)
        if uids: logging.info(f"添加路径点: {uids} -> {instance.waypoint}")


class ArrivedTarget(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        unit = federate.units.get(instance.uid)
        if unit is None:
            return
        unit.on_arrived_target()
        logging.info(f"节点到达目标: {instance.uid}")


@runtime_checkable
class LinkFederateProtocol(Protocol):
    links: "LinkHandler"
    networking_links: "LinkHandler"


class TransmitRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    to_uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    cast_type: Annotated[CastType, HLAParameterAnnotation(CastType)]
    next_hops: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    freq: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterAnnotation(MessageType)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: LinkFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        # if instance.message_type in {MessageType.HEARTBEAT, MessageType.TOPOLOGY}:
        #     links = federate.networking_links.get_uid_links(instance.freq, instance.from_uid)
        # else:
        #     links = federate.links.get_uid_links(instance.freq, instance.from_uid)
        # for link in links:
        #     if instance.message_type in {MessageType.HEARTBEAT, MessageType.TOPOLOGY}:
        #         if link.data.from_uid == instance.from_uid:
        #             link.transmit(instance, False)
        #         elif link.data.to_uid == instance.from_uid:
        #             link.transmit(instance, True)
        #         continue
        #     if link.data.to_uid in instance.next_hops and link.data.from_uid == instance.from_uid:
        #         link.transmit(instance, False)
        #     if link.data.from_uid in instance.next_hops and link.data.to_uid == instance.from_uid:
        #         link.transmit(instance, True)

        if instance.message_type in {MessageType.HEARTBEAT, MessageType.TOPOLOGY}:
            for link in federate.links.get_uid_links(instance.freq, instance.from_uid):
                if link.data.from_uid == instance.from_uid: link.transmit(instance, False)
                elif link.data.to_uid == instance.from_uid: link.transmit(instance, True)
        else:
            for link in federate.links.get_uid_links(instance.freq, instance.from_uid):
                if link.data.to_uid in instance.next_hops and link.data.from_uid == instance.from_uid:
                    link.transmit(instance, False)
                if link.data.from_uid in instance.next_hops and link.data.to_uid == instance.from_uid:
                    link.transmit(instance, True)


class ReceiveTransmitRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    to_uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    receive_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    cast_type: Annotated[CastType, HLAParameterAnnotation(CastType)]
    freq: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    message_type: Annotated[MessageType, HLAParameterAnnotation(MessageType)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]
    @classmethod
    def on_receive(cls, federate: UnitDataFederateProtocol, attr_values: Dict[ParameterHandle, bytes]) -> None:
        instance = cls.from_attrs(attr_values)
        if instance.message_type == MessageType.HEARTBEAT:
            unit = federate.units.get(instance.receive_uid)
            if unit: unit.on_receive_heartbeat(instance)
        else:
            unit = federate.units.get(instance.receive_uid)
            if unit: unit.on_receive_packet(instance)
