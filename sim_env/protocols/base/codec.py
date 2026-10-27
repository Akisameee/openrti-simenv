"""Base 私有发现帧和应用消息的 JSON 编解码。"""

import json

from pydantic import BaseModel

from ...messages import Message, MessageType
from ...mobility import Position


class DiscoveryFrame(BaseModel):
    """Base 发现帧的载荷，不注册为应用消息。"""

    from_uid: int
    lon: float
    lat: float
    alt: float


def encode_discovery(from_uid: int, position: Position) -> bytes:
    return json.dumps({
        'message_type': 'Discovery',
        'payload': dict(from_uid=from_uid, lon=position.lon, lat=position.lat, alt=position.alt),
    }, separators=(',', ':')).encode()


def encode_message(message: Message) -> bytes:
    return json.dumps({
        "message_type": message.message_type.name,
        "payload": message.model_dump(mode="json"),
    }, separators=(",", ":")).encode()


def decode_frame(payload: bytes) -> Message | DiscoveryFrame:
    envelope = json.loads(payload.decode())
    if envelope['message_type'] == 'Discovery':
        return DiscoveryFrame.model_validate(envelope['payload'])
    message_type = MessageType[envelope["message_type"]]
    return Message.resolve(message_type).model_validate(envelope["payload"])
