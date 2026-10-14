from ..common import ProtocolType
from ..messages import Message
from .common import ProtocolComponent, ProtocolContext
from .json_codec import decode_message, encode_message


class BaseProtocolComponent(ProtocolComponent):
    """原有 JSON 语义消息协议，按调用方指定的逻辑时间发送。"""

    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        if protocol_type != ProtocolType.Base:
            raise ValueError("BaseProtocolComponent requires ProtocolType.Base")
        super().__init__(protocol_type, context)

    def encode(self, message: Message) -> bytes:
        return encode_message(message)

    def decode(self, payload: bytes) -> Message:
        return decode_message(payload)
