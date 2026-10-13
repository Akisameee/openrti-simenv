from ..base import ProtocolType
from ..messages import Message
from .base import ProtocolComponent, ProtocolContext
from .json_codec import decode_message, encode_message


class Link16ProtocolComponent(ProtocolComponent):
    """Link16 接入组件；暂用共享 JSON Codec，由协议管理器接入固定 TDMA。"""

    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        if protocol_type != ProtocolType.Link16:
            raise ValueError("Link16ProtocolComponent requires ProtocolType.Link16")
        super().__init__(protocol_type, context)

    def encode(self, message: Message) -> bytes:
        return encode_message(message)

    def decode(self, payload: bytes) -> Message:
        return decode_message(payload)
