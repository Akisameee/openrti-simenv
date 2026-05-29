from enum import IntEnum
from functools import cached_property
from typing import Annotated

from pydantic import Field

from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAFixedRecord,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAinteger32BE,
)

from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin
from .core import beam_gain
from .patterns import (
    AntennaPatternTypeEnum32,
    AntennaPatternVariantStruct,
    BeamAntennaStruct,
    OmniAntennaStruct,
)


class EmbeddedSystem(HLAObject, meta_field=HLAObjectClassAnnotation(
    semantics="依附于宿主平台的嵌入式系统"
)):
    host_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="宿主平台 UID"
    )]


class FrequencyBand(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    freq_min: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]
    freq_max: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]

    @classmethod
    def empty(cls) -> "FrequencyBand":
        return cls.model_construct_fast(freq_min=0, freq_max=0)

    @classmethod
    def from_midpoint(cls, midpoint: float, bandwidth: float) -> "FrequencyBand":
        midpoint = int(midpoint)
        bandwidth = int(bandwidth)
        if bandwidth <= 0:
            return cls.empty()
        half_bandwidth = bandwidth // 2
        return cls.model_construct_fast(
            freq_min=midpoint - half_bandwidth,
            freq_max=midpoint + bandwidth - half_bandwidth,
        )

    def __tuple__(self) -> tuple[int, int]:
        return (self.freq_min, self.freq_max)

    def __str__(self) -> str:
        return str(self.__tuple__())
    
    @cached_property
    def bandwidth(self) -> float:
        return float(max(0, self.freq_max - self.freq_min))

    @cached_property
    def midpoint(self) -> float:
        return (self.freq_min + self.freq_max) / 2.0

    def check_overlap(self, other: "FrequencyBand") -> bool:
        return self.freq_min < other.freq_max and self.freq_max > other.freq_min

    def overlap(self, other: "FrequencyBand") -> float:
        return float(max(0, min(self.freq_max, other.freq_max) - max(self.freq_min, other.freq_min)))

    def overlap_ratio(self, other: "FrequencyBand") -> float:
        bandwidth = self.bandwidth
        if bandwidth <= 0:
            return 0.0
        return self.overlap(other) / bandwidth
    
    def __hash__(self):
        return hash((self.freq_min, self.freq_max))


class EmbeddedRadioDevice(
    EmbeddedSystem,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedSystem),
):
    id: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="无线电设备标识"
    )]
    target_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="当前锁定目标 UID"
    )] = Field(-1)
    freq_band: Annotated[FrequencyBand, HLAAttributeAnnotation(
        FrequencyBand,
        order="Receive",
        semantics="工作频段"
    )] = Field(default_factory=FrequencyBand.empty)
    attitude: Annotated[Attitude, HLAAttributeAnnotation(
        Attitude,
        order="Receive",
        semantics="无线电设备姿态"
    )]
    antenna_pattern: Annotated[AntennaPatternVariantStruct, HLAAttributeAnnotation(
        AntennaPatternVariantStruct,
        order="Receive",
        semantics="天线方向图数据"
    )]

    def get_gain(self, azimuth: float, elevation: float) -> float:
        if self.antenna_pattern.discriminant == AntennaPatternTypeEnum32.OmniDirectional:
            omni: OmniAntennaStruct = self.antenna_pattern.value
            return omni.gain
        if self.antenna_pattern.discriminant == AntennaPatternTypeEnum32.Beam:
            beam: BeamAntennaStruct = self.antenna_pattern.value
            return beam_gain(
                max_gain=beam.max_gain,
                min_gain=beam.min_gain,
                azimuth_width=beam.beam_azimuth_beamwidth,
                elevation_width=beam.beam_elevation_beamwidth,
                azimuth_decay=beam.azimuth_decay,
                elevation_decay=beam.elevation_decay,
                azimuth=round(azimuth - self.attitude.azimuth, 2),
                elevation=round(elevation - self.attitude.elevation, 2),
            )
        raise NotImplementedError(
            f"unsupported antenna pattern: {self.antenna_pattern.discriminant}"
        )

    @property
    def networking(self) -> bool:
        return self.target_uid != -1 and self.freq_band.bandwidth > 0


class FreqHopTableType(NamedEnumMixin, IntEnum):
    LORENZ = 0
    MSEQ = 1
