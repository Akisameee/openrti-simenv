from typing import Any, ClassVar, Dict, List, Type

from pydantic import BaseModel, Field

from .base import *


class TopologyLink(BaseModel):
    to_uid: int
    freq: float


class TopologyMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "TOPOLOGY",
        ProtocolType.LINK16: "TOPOLOGY",
    }
    topology: Dict[int, List[TopologyLink]] = Field(default_factory=dict)

    def to_payload(self, protocol_type: ProtocolType):
        return self._message_type_map[protocol_type], {
            from_uid: [
                {
                    "to_uid": link.to_uid,
                    "freq": link.freq,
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
        return cls(
            topology={
                int(from_uid): [
                    TopologyLink.model_validate(link)
                    for link in links
                ]
                for from_uid, links in payload.items()
            }
        )
