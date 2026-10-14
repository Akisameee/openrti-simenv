from typing import Annotated, Optional

from pydantic import Field

from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAinteger32BE,
)

from sim_env.common import ProtocolType
from sim_env.mobility import Attitude
from ..common import FrequencyBand
from ..core import beam_gain
from ..patterns import (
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


class EmbeddedRadioDevice(
    EmbeddedSystem,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedSystem),
):
    id: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="无线电设备标识"
    )]
    protocol_type: Annotated[ProtocolType, HLAAttributeAnnotation(
        ProtocolType,
        order="Receive",
        semantics="无线电设备协议类型"
    )]
    freq_band: Annotated[FrequencyBand, HLAAttributeAnnotation(
        FrequencyBand,
        order="Receive",
        semantics="工作频段"
    )] = Field(default_factory=FrequencyBand.empty)
    attitude: Annotated[Attitude, HLAAttributeAnnotation(
        Attitude,
        order="Receive",
        semantics="无线电设备姿态"
    )] = Field(default_factory=lambda: Attitude.from_rpy(0.0, 0.0, 0.0))
    antenna_pattern: Annotated[AntennaPatternVariantStruct, HLAAttributeAnnotation(
        AntennaPatternVariantStruct,
        order="Receive",
        semantics="天线方向图数据"
    )]

    def get_gain(self, azimuth: float = None, elevation: float = None) -> float:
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
    def active(self) -> bool:
        return self.freq_band.bandwidth > 0
