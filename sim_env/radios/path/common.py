from pydantic import Field
from typing import Annotated, Optional, Tuple

from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAunicodeString,
)

from ..common import FrequencyBand

RadioBandKey = Tuple[int, int]
RadioPathKey = Tuple[int, int, RadioBandKey]
RadioRxPathKey = Tuple[int, int, RadioBandKey]


class RadioPath(HLAObject, meta_field=HLAObjectClassAnnotation()):
    name: Annotated[Optional[str], HLAAttributeAnnotation(
        HLAunicodeString, order="Receive", semantics="链路名称"
    )] = Field(None)
    from_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="起始节点ID"
    )]
    to_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="目标节点ID"
    )]
    from_rxid: Annotated[Optional[int], HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="起始节点接收机 ID"
    )] = Field(None)
    to_rxid: Annotated[Optional[int], HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="目标节点接收机 ID"
    )] = Field(None)
    distance: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="距离"
    )] = Field(None)
    freq_band: Annotated[FrequencyBand, HLAAttributeAnnotation(
        FrequencyBand, order="Receive", semantics="工作频段"
    )]
    path_loss: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="路损"
    )] = Field(None)

    @property
    def edge(self) -> Tuple[int, int]:
        return (self.from_uid, self.to_uid)

    @property
    def key(self) -> RadioPathKey:
        return (
            self.from_uid,
            self.to_uid,
            self.freq_band.__tuple__(),
        )

    @property
    def freq(self) -> int:
        return int(self.freq_band.midpoint)
