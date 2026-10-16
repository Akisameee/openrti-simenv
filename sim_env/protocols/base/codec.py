"""框架语义消息的共享 JSON 编解码，不代表 Link16 标准报文格式。"""

import json

from ...messages import Message, MessageType


def encode_message(message: Message) -> bytes:
    return json.dumps({
        "message_type": message.message_type.name,
        "payload": message.model_dump(mode="json"),
    }, separators=(",", ":")).encode()


def decode_message(payload: bytes) -> Message:
    envelope = json.loads(payload.decode())
    message_type = MessageType[envelope["message_type"]]
    return Message.resolve(message_type).model_validate(envelope["payload"])
