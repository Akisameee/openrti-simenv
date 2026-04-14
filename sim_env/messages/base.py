from enum import IntEnum
from pydantic import BaseModel, Field
from typing import List, Optional, ClassVar, Dict, Tuple
from concurrent.futures import Future
import uuid

from hla import HLAIntEnumDataType
from sim_env.base import *
from ..utils import NamedEnumMixin

# class CastType(NamedEnumMixin, HLAIntEnumDataType):
#     UNICAST = 0
#     MULTICAST = 1
#     BROADCAST = 2

class MessageType(NamedEnumMixin, HLAIntEnumDataType):
    HEARTBEAT = 0
    ALLEY_POSITION = 1
    ENEMY_POSITION = 2
    TASK = 3
    TOPOLOGY = 4

class Message(BaseModel):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {}
    _message_key_map: ClassVar[Dict[ProtocolType, List[Tuple[str, str]]]] = {}

    def to_payload(self, protocol_type: ProtocolType) -> Tuple[str, dict]:
        if protocol_type not in self._message_type_map:
            raise NotImplementedError
        if protocol_type not in self._message_key_map:
            raise NotImplementedError
        return (
            self._message_type_map[protocol_type],
            {
                value: getattr(self, key)
                for key, value in self._message_key_map[protocol_type]
            }
        )
    
    @classmethod
    def from_payload(
        cls,
        protocol_type: ProtocolType,
        message_type_name: str,
        payload: dict,
    ) -> "Message":
        message_cls = None
        for message_cls in cls.__subclasses__():
            if message_cls._message_type_map[protocol_type] == message_type_name:
                break
        if message_cls is None:
            raise NotImplementedError
        payload_mapped = {
            key: payload[value]
            for key, value in message_cls._message_key_map[protocol_type]
        }
        return message_cls(**payload_mapped)

class PassiveReconMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "M.4",
        ProtocolType.LINK16: "J12.0"
    }
    timestamp: List[float]
    from_uid: List[int]
    freq: List[float]

class Packet(BaseModel):
    pid: str = Field(default_factory=lambda: str(uuid.uuid4()))
    cast_type: CastType
    from_uid: int
    to_uids: Optional[List[int]] = None
    freq: Optional[float] = None
    path: Optional[Dict[int, Union[int, List[int]]]] = None
    protocol_type: ProtocolType
    message_type: MessageType
    message: Message
    payload: Optional[bytes] = None
    