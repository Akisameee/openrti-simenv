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
from .base import CastType, ModulationType
from .messages import MessageType
from .radios.base import FrequencyBand


@runtime_checkable
class RunningFederateProtocol(Protocol):
    terminated: bool


class TerminationEvent(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    @classmethod
    def on_receive(
        cls,
        federate: RunningFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        federate.terminated = True
        logging.info("联邦终止运行")


@runtime_checkable
class UnitDataFederateProtocol(Protocol):
    units: Dict[int, "BaseUnit"]


class SetWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]
    @classmethod
    def on_receive(
        cls,
        federate: UnitDataFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        uids: List[int] = []
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.set_waypoint(instance.waypoint)
                uids.append(uid)
        if uids: logging.info("设置路径点: %s -> %s", uids, instance.waypoint)


class AddWaypointRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]
    @classmethod
    def on_receive(
        cls,
        federate: UnitDataFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        uids: List[int] = []
        for uid in instance.uids:
            if uid in federate.units:
                unit = federate.units[uid]
                unit.add_waypoint(instance.waypoint)
                uids.append(uid)
        if uids: logging.info("添加路径点: %s -> %s", uids, instance.waypoint)


class ArrivedTarget(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    @classmethod
    def on_receive(
        cls,
        federate: UnitDataFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        unit = federate.units.get(instance.uid)
        if unit is None:
            return
        unit.on_arrived_target()
        logging.info("节点到达目标: %s", instance.uid)


@runtime_checkable
class TransmitFederateProtocol(Protocol):
    def queue_transmit_request(
        self,
        request: "TransmitRequest",
    ) -> None: ...

    def queue_radio_emission(
        self,
        emission: "RadioEmission",
    ) -> None: ...


LinkFederateProtocol = TransmitFederateProtocol


class TransmitRequest(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    from_antenna_idx: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    to_uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    cast_type: Annotated[CastType, HLAParameterAnnotation(CastType)]
    next_hops: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    modulation_type: Annotated[ModulationType, HLAParameterAnnotation(ModulationType)]
    message_type: Annotated[MessageType, HLAParameterAnnotation(MessageType)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]
    @classmethod
    def on_receive(
        cls,
        federate: TransmitFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        federate.queue_transmit_request(instance)


class RadioEmission(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    start_time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    end_time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    from_antenna_idx: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    freq_band: Annotated[FrequencyBand, HLAParameterAnnotation(FrequencyBand)]

    @classmethod
    def on_receive(
        cls,
        federate: TransmitFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        federate.queue_radio_emission(instance)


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
    def on_receive(
        cls,
        federate: UnitDataFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
    ) -> None:
        instance = cls.from_attrs(attr_values)
        if instance.message_type == MessageType.HEARTBEAT:
            unit = federate.units.get(instance.receive_uid)
            if unit: unit.on_receive_heartbeat(instance)
        else:
            unit = federate.units.get(instance.receive_uid)
            if unit: unit.on_receive_packet(instance)
