import logging
from math import isfinite

from ...common import ProtocolType
from ...messages import HeartbeatMessage, Message, MessageType
from ..common import ProtocolComponent, ProtocolContext
from .codec import Link16Codec
from .messages import J22AirPPLI, J22ExtensionWord0


logger = logging.getLogger(__name__)
_LATITUDE_BITS = J22ExtensionWord0.wire_fields['latitude_code'].bits
_LONGITUDE_BITS = J22ExtensionWord0.wire_fields['longitude_code'].bits
_ALTITUDE_BITS = J22ExtensionWord0.wire_fields['altitude_code'].bits
_ALTITUDE_BIAS = 1000


def _encode_angle(value: float, limit: float, width: int) -> int:
    if not isfinite(value) or not -limit <= value <= limit:
        raise ValueError(f'angle must be finite and within [-{limit}, {limit}] degrees')
    return round((value + limit) / (2 * limit) * ((1 << width) - 2))


def _decode_angle(code: int, limit: float, width: int) -> float | None:
    if code == (1 << width) - 1:
        return None
    return code / ((1 << width) - 2) * (2 * limit) - limit


class Link16ProtocolComponent(ProtocolComponent):
    """自机位置心跳映射到本项目 J2.2 布局；其他发送类型记一次错误后忽略。"""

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
            message=encoder[2](self, message),
        )

    def decode(self, payload: bytes) -> Message | None:
        message_type, fields = Link16Codec.decode_message(payload)
        decoder = self._message_decoders.get(message_type)
        if decoder is None:
            raise ValueError(f'no business decoder registered for {message_type.__name__}')
        return decoder(self, fields['message'])

    def _encode_air_ppli(self, message: HeartbeatMessage) -> dict:
        maximum = (1 << _ALTITUDE_BITS) - 2 - _ALTITUDE_BIAS
        if not isfinite(message.alt) or not -_ALTITUDE_BIAS <= message.alt <= maximum:
            raise ValueError(f'altitude must be finite and within [-{_ALTITUDE_BIAS}, {maximum}] metres')
        return {
            'initial': {'track_number': message.from_uid},
            'extension': {
                'latitude_code': _encode_angle(message.lat, 90, _LATITUDE_BITS),
                'longitude_code': _encode_angle(message.lon, 180, _LONGITUDE_BITS),
                'altitude_code': round(message.alt) + _ALTITUDE_BIAS,
            },
        }

    def _decode_air_ppli(self, fields: dict) -> HeartbeatMessage | None:
        track_number = fields['initial']['track_number']
        extension = fields['extension']
        lat = _decode_angle(extension['latitude_code'], 90, _LATITUDE_BITS)
        lon = _decode_angle(extension['longitude_code'], 180, _LONGITUDE_BITS)
        altitude = extension['altitude_code']
        alt = None if altitude == (1 << _ALTITUDE_BITS) - 1 else float(altitude - _ALTITUDE_BIAS)
        if lat is None or lon is None or alt is None:
            logger.warning(
                '[link16] owner=%d ignoring J2.2 with incomplete position: track=%d',
                self.context.owner, track_number,
            )
            return None
        return HeartbeatMessage(from_uid=track_number, lat=lat, lon=lon, alt=alt)

    _message_encoders = {
        MessageType.Heartbeat: (HeartbeatMessage, J22AirPPLI, _encode_air_ppli),
    }
    _message_decoders = {
        J22AirPPLI: _decode_air_ppli,
    }
