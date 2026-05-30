from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field
from hla import (
    HLAAttributeAnnotation,
    HLAObjectClassAnnotation,
    HLAfloat64BE,
)
from .base import EmbeddedRadioDevice, AntennaPatternTypeEnum32

if TYPE_CHECKING:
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

    def get_tx_power(self, tx_pos: "Position", rx_pos: "Position") -> float:
        if self.antenna_pattern.discriminant == AntennaPatternTypeEnum32.OmniDirectional:
            return self.transmitted_power + self.get_gain()
        azimuth, elevation = tx_pos.azim_elev_to(rx_pos)
        return self.transmitted_power + self.get_gain(azimuth, elevation)
