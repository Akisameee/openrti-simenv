from typing import Any, ClassVar, Dict, List, Type

from pydantic import BaseModel, Field

from .base import *
from ..mobility import Position
from ..radios.base import FrequencyBand


class HeartbeatMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.Base: "Heartbeat",
        ProtocolType.Unknown: "Heartbeat",
        ProtocolType.Link11: "Heartbeat",
        ProtocolType.Link16: "Heartbeat",
        ProtocolType.Converter: "Heartbeat",
    }
    from_uid: int
    lon: float
    lat: float
    alt: float

    def to_payload(self, protocol_type: ProtocolType):
        return self._message_type_map[protocol_type], self.model_dump(mode="json")

    @classmethod
    def from_payload(
        cls: Type["HeartbeatMessage"],
        protocol_type: ProtocolType,
        message_type_name: str,
        payload: Dict[str, Any],
    ) -> "HeartbeatMessage":
        return cls.model_validate(payload)

    def to_position(self) -> Position:
        return Position.from_lla(self.lon, self.lat, self.alt)


class TopologyLink(BaseModel):
    to_uid: int
    freq_band: FrequencyBand


class TopologyMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.Base: "Topology",
        ProtocolType.Unknown: "Topology",
        ProtocolType.Link11: "Topology",
        ProtocolType.Link16: "Topology",
        ProtocolType.Converter: "Topology",
    }
    topology: Dict[int, List[TopologyLink]] = Field(default_factory=dict)

    def to_payload(self, protocol_type: ProtocolType):
        return self._message_type_map[protocol_type], {
            from_uid: [
                {
                    "to_uid": link.to_uid,
                    "freq_band": link.freq_band.model_dump(mode="json"),
                }
                for link in links
            ]
            for from_uid, links in self.topology.items()
        }

    @classmethod
    def from_payload(
        cls: Type["TopologyMessage"],
        protocol_type: ProtocolType,
        message_type_name: str,
        payload: Dict[Any, List[Dict[str, Any]]],
    ) -> "TopologyMessage":
        if "topology" in payload:
            payload = payload["topology"]
        return cls(
            topology={
                int(from_uid): [
                    TopologyLink.model_validate(link)
                    for link in links
                ]
                for from_uid, links in payload.items()
            }
        )
