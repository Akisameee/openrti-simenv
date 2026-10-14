from __future__ import annotations

from typing import TYPE_CHECKING

from hla import (
    HLAObjectClassAnnotation,
)

from .common import EmbeddedRadioDevice, AntennaPatternTypeEnum32

if TYPE_CHECKING:
    from sim_env.mobility import Position


class RadioReceiver(
    EmbeddedRadioDevice,
    meta_field=HLAObjectClassAnnotation(parent=EmbeddedRadioDevice),
):
    def get_rx_gain(self, tx_pos: "Position", rx_pos: "Position") -> float:
        if self.antenna_pattern.discriminant == AntennaPatternTypeEnum32.OmniDirectional:
            return self.get_gain()
        azimuth, elevation = rx_pos.azim_elev_to(tx_pos)
        return self.get_gain(azimuth, elevation)
