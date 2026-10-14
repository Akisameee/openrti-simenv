from pydantic import BaseModel, Field
from typing import Callable, ClassVar, Dict, List, Optional, Type, TypeVar, Union
import uuid

from hla import HLAIntEnumDataType
from sim_env.common import CastType, ProtocolType
from ..utils import NamedEnumMixin

class MessageType(NamedEnumMixin, HLAIntEnumDataType):
    Heartbeat = 0
    AlleyPosition = 1
    EnemyPosition = 2
    Task = 3
    Topology = 4


class Message(BaseModel):
    message_type: ClassVar[MessageType]

    @classmethod
    def resolve(cls, message_type: MessageType) -> Type["Message"]:
        try:
            return MESSAGE_REGISTRY[message_type]
        except KeyError as exc:
            raise ValueError(f"Unregistered message type: {message_type.name}") from exc


MESSAGE_REGISTRY: Dict[MessageType, Type[Message]] = {}
MessageT = TypeVar("MessageT", bound=Message)


def register_message(
    message_type: MessageType,
) -> Callable[[Type[MessageT]], Type[MessageT]]:
    def decorator(message_cls: Type[MessageT]) -> Type[MessageT]:
        if message_type in MESSAGE_REGISTRY:
            raise ValueError(f"Duplicate message type: {message_type.name}")
        message_cls.message_type = message_type
        MESSAGE_REGISTRY[message_type] = message_cls
        return message_cls
    return decorator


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
    
