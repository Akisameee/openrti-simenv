import json

from ..messages import Message, MessageType
from .base import ProtocolComponent


class SemanticJsonProtocolComponent(ProtocolComponent):
    def encode(self, message: Message) -> bytes:
        return json.dumps({
            "message_type": message.message_type.name,
            "payload": message.model_dump(mode="json"),
        }, separators=(",", ":")).encode()

    def decode(self, payload: bytes) -> Message:
        envelope = json.loads(payload.decode())
        message_type = MessageType[envelope["message_type"]]
        return Message.resolve(message_type).model_validate(envelope["payload"])
