import logging

from ..common import ProtocolType
from ..messages import HeartbeatMessage, Message, MessageType
from .common import ProtocolComponent, ProtocolContext
from .link16_codec import Link16Codec
from .link16_messages import J22AirPPLI


logger = logging.getLogger(__name__)


def _heartbeat_fields(message: HeartbeatMessage) -> dict:
    return J22AirPPLI.position_fields(
        track_number=message.from_uid, lat=message.lat, lon=message.lon, alt=message.alt,
    )


class Link16ProtocolComponent(ProtocolComponent):
    """自机位置心跳映射到本项目 J2.2 布局；其他发送类型记一次错误后忽略。"""

    _message_encoders = {
        MessageType.Heartbeat: (HeartbeatMessage, J22AirPPLI, _heartbeat_fields),
    }

    def __init__(self, protocol_type: ProtocolType, context: ProtocolContext) -> None:
        if protocol_type != ProtocolType.Link16:
            raise ValueError("Link16ProtocolComponent requires ProtocolType.Link16")
        super().__init__(protocol_type, context)
        self._ignored_message_types: set[MessageType] = set()

    def encode(self, message: Message) -> bytes | None:
        encoder = self._message_encoders.get(message.message_type)
        if encoder is None or not isinstance(message, encoder[0]):
            if message.message_type not in self._ignored_message_types:
                logger.error(
                    '[link16] owner=%d unsupported message type %s; ignoring messages of this type',
                    self.context.owner, message.message_type.name,
                )
                self._ignored_message_types.add(message.message_type)
            return None
        # 当前场景约定 UID 直接作为 15 位站号，越界由 Codec 拒绝，不截位。
        return Link16Codec.encode_message(
            encoder[1], header={'source_track_number': self.context.owner},
            message=encoder[2](message),
        )

    def decode(self, payload: bytes) -> Message | None:
        message_type, fields = Link16Codec.decode_message(payload)
        decoder = self._message_decoders.get(message_type)
        if decoder is None:
            raise ValueError(f'no business decoder registered for {message_type.__name__}')
        return decoder(self, fields['message'])

    def _decode_air_ppli(self, fields: dict) -> HeartbeatMessage | None:
        track_number, lat, lon, alt = J22AirPPLI.position_from_fields(fields)
        if lat is None or lon is None or alt is None:
            logger.warning(
                '[link16] owner=%d ignoring J2.2 with incomplete position: track=%d',
                self.context.owner, track_number,
            )
            return None
        return HeartbeatMessage(from_uid=track_number, lat=lat, lon=lon, alt=alt)

    _message_decoders = {
        J22AirPPLI: _decode_air_ppli,
    }
