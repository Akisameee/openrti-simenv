from __future__ import annotations

from pydantic import Field
from typing import Annotated, List

from hla import (
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAFixedRecord,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAvariableArray,
)
from sim_env.mobility import Attitude

from .antenna import Antenna
from .base import EmbeddedSystem, FrequencyBand


class BeamAntennaPatternData(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    attitude: Annotated[Attitude, HLARecordFieldAnnotation(
        Attitude,
        semantics="天线姿态"
    )]
    max_gain: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="最大增益 (dBi)"
    )]
    min_gain: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="最小增益 (dBi)"
    )]
    azimuth_width: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="方位角主瓣宽度 (弧度制)"
    )]
    elevation_width: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="俯仰角主瓣宽度 (弧度制)"
    )]
    azimuth_decay: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="方位角旁瓣衰减因子"
    )]
    elevation_decay: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="俯仰角旁瓣衰减因子"
    )]

    @classmethod
    def from_antenna(cls, antenna: Antenna) -> "BeamAntennaPatternData":
        return cls.model_construct_fast(
            attitude=antenna.attitude.model_copy(),
            max_gain=antenna.max_gain,
            min_gain=antenna.min_gain,
            azimuth_width=antenna.azimuth_width,
            elevation_width=antenna.elevation_width,
            azimuth_decay=antenna.azimuth_decay,
            elevation_decay=antenna.elevation_decay,
        )


AntennaPatternData = HLAvariableArray[BeamAntennaPatternData]


class RadioTransmitter(
    EmbeddedSystem,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedSystem),
):
    radio_index: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="宿主平台内 radio 编号"
    )]
    freq_band: Annotated[FrequencyBand, HLAAttributeAnnotation(
        FrequencyBand,
        order="Receive",
        semantics="工作频段"
    )] = Field(default_factory=FrequencyBand.empty)
    transmitted_power: Annotated[float, HLAAttributeAnnotation(
        HLAfloat64BE,
        order="Receive",
        semantics="平均发射功率 (dBm)"
    )] = Field(15.0)
    antenna_pattern_data: Annotated[List[BeamAntennaPatternData], HLAAttributeAnnotation(
        AntennaPatternData,
        order="Receive",
        semantics="天线方向图数据"
    )] = Field(default_factory=list)

    @classmethod
    def from_antenna(cls, host_uid: int, antenna: Antenna) -> "RadioTransmitter":
        return cls.model_construct_fast(
            host_uid=host_uid,
            radio_index=antenna.idx,
            freq_band=antenna.freq_band.model_copy(),
            transmitted_power=antenna.transmit_power,
            antenna_pattern_data=[BeamAntennaPatternData.from_antenna(antenna)],
        )
