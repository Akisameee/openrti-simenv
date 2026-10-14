from typing import Annotated, List

from hla import (
    HLAInteraction,
    HLAInteractionClassAnnotation,
    HLAParameterAnnotation,
    HLAfloat64BE,
    HLAinteger32BE,
    HLAbyte,
    HLAvariableArray
)
from .mobility import Position
from .radios.common import FrequencyBand, ModulationType

class TerminationEvent(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    pass


class SetWaypoint(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]


class AddWaypoint(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uids: Annotated[List[int], HLAParameterAnnotation(HLAvariableArray[HLAinteger32BE])]
    waypoint: Annotated[Position, HLAParameterAnnotation(Position)]


class ArrivedTarget(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="Receive")):
    uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]


class RadioSignal(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    duration: Annotated[float, HLAParameterAnnotation(HLAfloat64BE)]
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    from_txid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    freq_band: Annotated[FrequencyBand, HLAParameterAnnotation(FrequencyBand)]
    modulation_type: Annotated[ModulationType, HLAParameterAnnotation(ModulationType)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]

class ReceiveSignal(HLAInteraction, meta_field=HLAInteractionClassAnnotation(order="TimeStamp")):
    from_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    from_txid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    receive_uid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    receive_rxid: Annotated[int, HLAParameterAnnotation(HLAinteger32BE)]
    payload: Annotated[bytes, HLAParameterAnnotation(HLAbyte)]
