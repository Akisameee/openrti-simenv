"""J 系列业务结构；J2.2 的未知位布局采用本项目仿真定义。"""

from math import isfinite
from typing import Sequence

from scapy.fields import BitField, Field, PacketField

from .link16_codec import (
    Link16Codec, Link16ContinuationWord, Link16ExtensionWord, Link16InitialWord, Link16Word,
)
from .packet import FastPacket


_LATITUDE_BITS = 23
_LONGITUDE_BITS = 24
_ALTITUDE_BITS = 16
_ALTITUDE_BIAS = 1000


def _replace_information(word_type: type[Link16Word], fields: list[BitField]) -> list[Field]:
    """只替换通用字的信息区；fields 仍按 Scapy 的高位到低位顺序声明。"""
    result = []
    for field in word_type.fields_desc:
        if field.name == 'information':
            if sum(int(part.sz * 8) for part in fields) != int(field.sz * 8):
                raise ValueError(f'{word_type.__name__} information width does not match')
            result.extend(fields)
        else:
            result.append(field.copy())
    return result


class J22InitialWord(Link16InitialWord):
    name = 'J2.2 Air PPLI Initial Word'
    constant_fields = Link16InitialWord.constant_fields + ('label', 'sublabel', 'message_length_indicator')
    # 标签 2、子标签 2、MLI 2：DSTO-TN-1257 附录中的三字 J2.2 样例。
    label = 2
    sublabel = 2
    message_length_indicator = 2
    fields_desc = _replace_information(Link16InitialWord, [
        # I bit 28..69：本项目预留，解码时保留原始位值。
        BitField('reserved', 0, 42),
        # 位宽 15：Ersatz Schema 的 MEDIUM 记录，未获原标准确认。
        # I bit 13..27：本项目分配。存储整数站号，八进制仅为显示形式。
        BitField('track_number', 0, 15),
    ])


class J22ExtensionWord0(Link16ExtensionWord):
    name = 'J2.2 Air PPLI Extension Word 0'
    # E0 的序号来自它在字序列中的位置，不额外占用业务位。
    fields_desc = _replace_information(Link16ExtensionWord, [
        # E0 bit 65..69：本项目预留，解码时保留原始位值。
        BitField('reserved', 0, 5),
        # 位宽 16、E0 bit 49..64：均为本项目定义。
        # 量化 1 m，code=round(高度)+1000，全 1 表示未知，均为本项目定义。
        BitField('altitude_code', (1 << _ALTITUDE_BITS) - 1, _ALTITUDE_BITS),
        # 位宽 24：Ersatz Schema 的 LOW 推测；E0 bit 25..48：本项目分配。
        # [-180,180] 度线性映射到 0..2^24-2，全 1 表示未知，均为本项目定义。
        BitField('longitude_code', (1 << _LONGITUDE_BITS) - 1, _LONGITUDE_BITS),
        # 位宽 23：Ersatz Schema 的 LOW 推测；E0 bit 2..24：本项目分配。
        # [-90,90] 度线性映射到 0..2^23-2，全 1 表示未知，均为本项目定义。
        BitField('latitude_code', (1 << _LATITUDE_BITS) - 1, _LATITUDE_BITS),
    ])


class J22ContinuationWord1(Link16ContinuationWord):
    name = 'J2.2 Air PPLI Continuation Word 1'
    constant_fields = Link16ContinuationWord.constant_fields + ('continuation_label',)
    # C1 标签 1：DSTO-TN-1257 附录的公开样例。
    continuation_label = 1
    fields_desc = _replace_information(Link16ContinuationWord, [
        # C1 bit 7..69：本项目预留，后续可拆成更多字段；解码时保留原始位值。
        BitField('reserved', 0, 63),
    ])


def _encode_angle(value: float | None, limit: float, width: int) -> int:
    unknown = (1 << width) - 1
    if value is None:
        return unknown
    if not isfinite(value) or not -limit <= value <= limit:
        raise ValueError(f'angle must be finite and within [-{limit}, {limit}] degrees')
    return round((value + limit) / (2 * limit) * (unknown - 1))


def _decode_angle(code: int, limit: float, width: int) -> float | None:
    unknown = (1 << width) - 1
    if code == unknown:
        return None
    return code / (unknown - 1) * (2 * limit) - limit


def _encode_altitude(value: float | None) -> int:
    unknown = (1 << _ALTITUDE_BITS) - 1
    if value is None:
        return unknown
    maximum = unknown - 1 - _ALTITUDE_BIAS
    if not isfinite(value) or not -_ALTITUDE_BIAS <= value <= maximum:
        raise ValueError(f'altitude must be finite and within [-{_ALTITUDE_BIAS}, {maximum}] metres')
    return round(value) + _ALTITUDE_BIAS


@Link16Codec.register_message(2, 2)
class J22AirPPLI(FastPacket):
    """本项目三字 J2.2 仿真布局；物理量为度/米，未知值为 None。"""

    fields_desc = [
        PacketField('initial', J22InitialWord(), J22InitialWord),
        PacketField('extension', J22ExtensionWord0(), J22ExtensionWord0),
        PacketField('continuation', J22ContinuationWord1(), J22ContinuationWord1),
    ]

    def validate(self) -> None:
        for word, word_type in (
            (self.initial, J22InitialWord),
            (self.extension, J22ExtensionWord0),
            (self.continuation, J22ContinuationWord1),
        ):
            if not isinstance(word, word_type) or word.payload:
                raise ValueError(f'J2.2 requires a standalone {word_type.__name__}')
            word._validate()
        if (self.initial.label, self.initial.sublabel, self.initial.message_length_indicator) != (2, 2, 2):
            raise ValueError('J2.2 requires label=2, sublabel=2 and MLI=2')
        if self.continuation.continuation_label != 1:
            raise ValueError('J2.2 requires continuation word C1')

    @property
    def words(self) -> tuple[J22InitialWord, J22ExtensionWord0, J22ContinuationWord1]:
        self.validate()
        return self.initial, self.extension, self.continuation

    @classmethod
    def position_fields(
        cls,
        track_number: int,
        *,
        lat: float | None = None,
        lon: float | None = None,
        alt: float | None = None,
    ) -> dict:
        """将站号与位置转换为嵌套的原始字段值。"""
        if not isinstance(track_number, int) or not 0 <= track_number < (1 << 15):
            raise ValueError('track_number does not fit an unsigned 15-bit field')
        return {
            'initial': {'track_number': track_number},
            'extension': {
                'latitude_code': _encode_angle(lat, 90, _LATITUDE_BITS),
                'longitude_code': _encode_angle(lon, 180, _LONGITUDE_BITS),
                'altitude_code': _encode_altitude(alt),
            },
        }

    @staticmethod
    def position_from_fields(fields: dict) -> tuple[int, float | None, float | None, float | None]:
        """将解码后的原始字段值转换为站号与位置。"""
        extension = fields['extension']
        altitude = extension['altitude_code']
        return (
            fields['initial']['track_number'],
            _decode_angle(extension['latitude_code'], 90, _LATITUDE_BITS),
            _decode_angle(extension['longitude_code'], 180, _LONGITUDE_BITS),
            None if altitude == (1 << _ALTITUDE_BITS) - 1 else float(altitude - _ALTITUDE_BIAS),
        )

    @classmethod
    def from_position(
        cls,
        track_number: int,
        *,
        lat: float | None = None,
        lon: float | None = None,
        alt: float | None = None,
    ) -> 'J22AirPPLI':
        fields = cls.position_fields(track_number, lat=lat, lon=lon, alt=alt)
        message = cls(
            initial=J22InitialWord(**fields['initial']),
            extension=J22ExtensionWord0(**fields['extension']),
            continuation=J22ContinuationWord1(),
        )
        message.validate()
        return message

    @classmethod
    def from_words(cls, words: Sequence[Link16Word]) -> 'J22AirPPLI':
        if len(words) != 3:
            raise ValueError('J2.2 requires exactly three words: I, E0 and C1')
        word_types = (Link16InitialWord, Link16ExtensionWord, Link16ContinuationWord)
        for word, word_type in zip(words, word_types):
            if not isinstance(word, word_type) or word.payload:
                raise ValueError('J2.2 requires standalone words in I, E0, C1 order')
        message = cls(b''.join(bytes(word) for word in words))
        message.validate()
        return message

    @property
    def track_number(self) -> int:
        return self.initial.track_number

    @property
    def lat(self) -> float | None:
        return _decode_angle(self.extension.latitude_code, 90, _LATITUDE_BITS)

    @property
    def lon(self) -> float | None:
        return _decode_angle(self.extension.longitude_code, 180, _LONGITUDE_BITS)

    @property
    def alt(self) -> float | None:
        code = self.extension.altitude_code
        return None if code == (1 << _ALTITUDE_BITS) - 1 else float(code - _ALTITUDE_BIAS)
