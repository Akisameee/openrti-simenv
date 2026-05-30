from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field
from hla import (
    HLAAttributeAnnotation,
    HLAObjectClassAnnotation,
    HLAfloat64BE,
)
from ...base import ModulationType
from .base import EmbeddedRadioDevice, AntennaPatternTypeEnum32

if TYPE_CHECKING:
    from ...interactions import RadioSignal
    from sim_env.mobility import Position


class RadioTransmitter(
    EmbeddedRadioDevice,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedRadioDevice),
):
    transmitted_power: Annotated[float, HLAAttributeAnnotation(
        HLAfloat64BE,
        order="Receive",
        semantics="平均发射功率 (dBm)"
    )] = Field(15.0)
    modulation_type: Annotated[ModulationType, HLAAttributeAnnotation(
        ModulationType,
        order="Receive",
        semantics="调制方式"
    )] = Field(ModulationType.QPSK)

    def get_bitrate(self) -> float:
        bitrate = self.freq_band.bandwidth * self.modulation_type.spectral_efficiency
        if bitrate <= 0:
            raise ValueError("radio bitrate must be positive")
        return bitrate

    def get_transmit_duration(self, payload: bytes) -> float:
        return len(payload) * 8 / self.get_bitrate()

    def get_signal(self, payload: bytes, start_time: float) -> "RadioSignal":
        from ...interactions import RadioSignal
        return RadioSignal.model_construct_fast(
            start_time=start_time,
            end_time=start_time + self.get_transmit_duration(payload),
            from_uid=self.host_uid,
            from_txid=self.id,
            freq_band=self.freq_band,
            modulation_type=self.modulation_type,
            payload=payload,
        )

    def get_tx_power(self, tx_pos: "Position", rx_pos: "Position") -> float:
        if self.antenna_pattern.discriminant == AntennaPatternTypeEnum32.OmniDirectional:
            return self.transmitted_power + self.get_gain()
        azimuth, elevation = tx_pos.azim_elev_to(rx_pos)
        return self.transmitted_power + self.get_gain(azimuth, elevation)
