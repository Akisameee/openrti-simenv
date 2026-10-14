from typing import Any, ClassVar, Protocol, runtime_checkable

from ..codec.common import (
    ASCIICharCodec,
    BooleanCodec,
    BytesCodec,
    HLACodec,
    StringCodec,
    StructValueCodec,
)
    

@runtime_checkable
class HLADataType(Protocol):
    @classmethod
    def encode(cls, value: Any) -> bytes: ...
    @classmethod
    def decode(cls, b: bytes) -> Any: ...


class HLAPrimitiveDataType:
    _hla_codec: ClassVar[HLACodec]

    @classmethod
    def encode(cls, value: Any) -> bytes:
        return cls._hla_codec.encode(value)

    @classmethod
    def decode(cls, b: bytes) -> Any:
        return cls._hla_codec.decode(b)


class HLAStructPrimitiveDataType(HLAPrimitiveDataType):
    pass
    

class HLAASCIIchar(HLAPrimitiveDataType):
    _hla_codec = ASCIICharCodec()


class HLAunicodeChar(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("H")


class HLAboolean(HLAPrimitiveDataType):
    _hla_codec = BooleanCodec()


class HLAbyte(HLAPrimitiveDataType):
    _hla_codec = BytesCodec(signed_length=False)


class HLAoctet(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("B")


class HLAinteger16BE(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("h")


class HLAinteger32BE(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("i")


class HLAinteger64BE(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("q")


class HLAfloat32BE(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("f")


class HLAfloat64BE(HLAStructPrimitiveDataType):
    _hla_codec = StructValueCodec("d")


class HLAASCIIstring(HLAPrimitiveDataType):
    _hla_codec = StringCodec("ascii")


class HLAunicodeString(HLAPrimitiveDataType):
    _hla_codec = StringCodec("utf-16-be")
