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
    HLAInteractionClassAnnotation,
    HLAParameterAnnotation,
    HLAfloat64BE,
    HLAinteger32BE,
    HLAbyte,
    HLAvariableArray
)
from .mobility import Pose, Position
from .base import ModulationType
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
        time: float | None,
    ) -> None:
        federate.terminated = True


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
        time: float | None,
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
        time: float | None,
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
        time: float | None,
    ) -> None:
        instance = cls.from_attrs(attr_values)
        unit = federate.units.get(instance.uid)
        if unit is None:
            return
        unit.on_arrived_target()
        logging.info("节点到达目标: %s", instance.uid)


@runtime_checkable
class TransmitFederateProtocol(Protocol):
    def queue_radio_signal(
        self,
        signal: "RadioSignal",
        start_time: float,
    ) -> None: ...


class RadioSignal(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    duration: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    from_txid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    freq_band: Annotated[FrequencyBand, HLAParameterAnnotation(FrequencyBand)]
    modulation_type: Annotated[ModulationType, HLAParameterAnnotation(ModulationType)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]

    @classmethod
    def on_receive(
        cls,
        federate: TransmitFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
        time: float | None,
    ) -> None:
        instance = cls.from_attrs(attr_values)
        start_time = time if time is not None else getattr(federate, "time", 0.0)
        federate.queue_radio_signal(instance, start_time)


class ReceiveSignal(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    time: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    receive_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]
    @classmethod
    def on_receive(
        cls,
        federate: UnitDataFederateProtocol,
        attr_values: Dict[ParameterHandle, bytes],
        time: float | None,
    ) -> None:
        instance = cls.from_attrs(attr_values)
        unit = federate.units.get(instance.receive_uid)
        if unit:
            unit.on_receive_packet(instance)
