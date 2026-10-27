from typing import Dict, List

from pydantic import BaseModel, Field

from .common import *
from ..radios.common import FrequencyBand


class TopologyLink(BaseModel):
    to_uid: int
    freq_band: FrequencyBand


@register_message(MessageType.Topology)
class TopologyMessage(Message):
    topology: Dict[int, List[TopologyLink]] = Field(default_factory=dict)
