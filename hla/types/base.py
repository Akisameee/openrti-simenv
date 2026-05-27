import construct as cs
import struct
from typing import Any, List, Tuple, Union, Protocol, Type, runtime_checkable
    

@runtime_checkable
class HLADataType(Protocol):
    _construct: cs.Construct
    @classmethod
    def encode(cls, value: Any) -> bytes: ...
    @classmethod
    def decode(cls, b: bytes) -> Any: ...


class HLAPrimitiveDataType:
    _construct: cs.Construct
    @classmethod
    def encode(cls, value: Any) -> bytes:
        return cls._construct.build(value)
    @classmethod
    def decode(cls, b: bytes) -> Any:
        return cls._construct.parse(b)


class HLAStructPrimitiveDataType(HLAPrimitiveDataType):
    _struct: struct.Struct

    @classmethod
    def encode(cls, value: Any) -> bytes:
        return cls._struct.pack(value)

    @classmethod
    def decode(cls, b: bytes) -> Any:
        return cls._struct.unpack(b)[0]
    

class HLAASCIIchar(HLAPrimitiveDataType):
    _construct = cs.Bytes(1)

    @classmethod
    def encode(cls, value: bytes) -> bytes:
        if len(value) != 1:
            raise ValueError("HLAASCIIchar requires exactly one byte")
        return value

    @classmethod
    def decode(cls, b: bytes) -> bytes:
        if len(b) != 1:
            raise ValueError("HLAASCIIchar requires exactly one byte")
        return b


class HLAunicodeChar(HLAStructPrimitiveDataType):
    _construct = cs.Int16ub
    _struct = struct.Struct(">H")


class HLAboolean(HLAPrimitiveDataType):
    _construct = cs.Flag

    @classmethod
    def encode(cls, value: bool) -> bytes:
        return b"\x01" if value else b"\x00"

    @classmethod
    def decode(cls, b: bytes) -> bool:
        if len(b) != 1:
            raise ValueError("HLAboolean requires exactly one byte")
        return b[0] != 0


class HLAbyte(HLAPrimitiveDataType):
    _construct = cs.Prefixed(cs.Int32ub, cs.GreedyBytes)
    _length_struct = struct.Struct(">I")

    @classmethod
    def encode(cls, value: bytes) -> bytes:
        return cls._length_struct.pack(len(value)) + value

    @classmethod
    def decode(cls, b: bytes) -> bytes:
        length = cls._length_struct.unpack(b[:4])[0]
        return b[4:4 + length]


class HLAoctet(HLAStructPrimitiveDataType):
    _construct = cs.Int8ub
    _struct = struct.Struct(">B")


class HLAinteger16BE(HLAStructPrimitiveDataType):
    _construct = cs.Int16sb
    _struct = struct.Struct(">h")


class HLAinteger32BE(HLAStructPrimitiveDataType):
    _construct = cs.Int32sb
    _struct = struct.Struct(">i")


class HLAinteger64BE(HLAStructPrimitiveDataType):
    _construct = cs.Int64sb
    _struct = struct.Struct(">q")


class HLAfloat32BE(HLAStructPrimitiveDataType):
    _construct = cs.Float32b
    _struct = struct.Struct(">f")


class HLAfloat64BE(HLAStructPrimitiveDataType):
    _construct = cs.Float64b
    _struct = struct.Struct(">d")


class HLAASCIIstring(HLAPrimitiveDataType):
    _construct = cs.PascalString(cs.Int32sb, "ascii")
    _length_struct = struct.Struct(">i")

    @classmethod
    def encode(cls, value: str) -> bytes:
        b = value.encode("ascii")
        return cls._length_struct.pack(len(b)) + b

    @classmethod
    def decode(cls, b: bytes) -> str:
        length = cls._length_struct.unpack(b[:4])[0]
        return b[4:4 + length].decode("ascii")


class HLAunicodeString(HLAPrimitiveDataType):
    _construct = cs.PascalString(cs.Int32sb, "utf-16-be")
    _length_struct = struct.Struct(">i")

    @classmethod
    def encode(cls, value: str) -> bytes:
        b = value.encode("utf-16-be")
        return cls._length_struct.pack(len(b)) + b

    @classmethod
    def decode(cls, b: bytes) -> str:
        length = cls._length_struct.unpack(b[:4])[0]
        return b[4:4 + length].decode("utf-16-be")
