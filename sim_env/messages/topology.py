from typing import Dict, List

from pydantic import BaseModel, Field

from .common import *
from ..mobility import Position
from ..radios.common import FrequencyBand


@register_message(MessageType.Heartbeat)
class HeartbeatMessage(Message):
    from_uid: int
    lon: float
    lat: float
    alt: float

    def to_position(self) -> Position:
        return Position.from_lla(self.lon, self.lat, self.alt)


class TopologyLink(BaseModel):
    to_uid: int
    freq_band: FrequencyBand


@register_message(MessageType.Topology)
class TopologyMessage(Message):
    topology: Dict[int, List[TopologyLink]] = Field(default_factory=dict)
