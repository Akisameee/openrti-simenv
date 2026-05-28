from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field

from hla import (
    HLAAttributeAnnotation,
    HLAObjectClassAnnotation,
    HLAfloat64BE,
    HLAinteger32BE,
)
from sim_env.mobility import Attitude

from .base import EmbeddedSystem, FrequencyBand
from .core import beam_gain
from .patterns import (
    AntennaPatternTypeEnum32,
    AntennaPatternVariantStruct,
    BeamAntennaStruct,
    OmniAntennaStruct,
)

if TYPE_CHECKING:
    from sim_env.mobility import Position


class RadioTransmitter(
    EmbeddedSystem,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedSystem),
):
    txid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE,
        order="Receive",
        semantics="发射机标识"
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
    transmitted_power: Annotated[float, HLAAttributeAnnotation(
        HLAfloat64BE,
        order="Receive",
        semantics="平均发射功率 (dBm)"
    )] = Field(15.0)
    attitude: Annotated[Attitude, HLAAttributeAnnotation(
        Attitude,
        order="Receive",
        semantics="发射机姿态"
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

    def get_tx_power(self, tx_pos: "Position", rx_pos: "Position") -> float:
        azimuth, elevation = tx_pos.azim_elev_to(rx_pos)
        return self.transmitted_power + self.get_gain(azimuth, elevation)

    @property
    def working(self) -> bool:
        return self.target_uid != -1 and self.freq_band.bandwidth > 0
