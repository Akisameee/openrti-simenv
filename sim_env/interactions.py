from rti1516e import (
    InteractionClassHandle,
    ParameterHandle,
    MessageRetractionHandle
)
import logging
from typing import TYPE_CHECKING, Dict, Annotated
if TYPE_CHECKING:
    from .monitor.federate import MonitorFederate

from hla import HLAInteraction, HLAInteractionClassMetaField, HLAParameterMetaField, HLAfloat64BE


class PlayRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField(order="Receive")):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)] = 0.0
    @classmethod
    def on_receive(cls, federate: "MonitorFederate", attr_values: Dict[ParameterHandle, bytes]) -> None:
        if federate.paused:
            federate.paused = False
            logging.info("开始运行")


class PauseRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField()):
    time: Annotated[float, HLAParameterMetaField(HLAfloat64BE)] = 0.0
    @classmethod
    def on_receive(cls, federate: "MonitorFederate", attr_values: Dict[ParameterHandle, bytes]) -> None:
        if not federate.paused:
            federate.paused = True
            logging.info("暂停运行")


class ResetRequest(HLAInteraction, meta_field=HLAInteractionClassMetaField()): pass