import struct
from enum import IntEnum
from typing import Any, List, Optional, Tuple, Type


class HLACodec:
    fixed_size: Optional[int] = None

    def encode(self, value: Any) -> bytes:
        raise NotImplementedError

    def decode(self, b: bytes, target: Any = None) -> Any:
        value, _ = self.decode_from(b, 0, target)
        return value

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[Any, int]:
        raise NotImplementedError


class StructValueCodec(HLACodec):
    def __init__(self, fmt: str) -> None:
        self.fmt = fmt
        self.struct = struct.Struct(">" + fmt)
        self.fixed_size = self.struct.size

    def to_wire(self, value: Any) -> Any:
        return value

    def from_wire(self, value: Any) -> Any:
        return value

    def encode(self, value: Any) -> bytes:
        return self.struct.pack(self.to_wire(value))

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[Any, int]:
        value = self.struct.unpack_from(b, offset)[0]
        return self.from_wire(value), offset + self.struct.size

    def append_wire_values(self, value: Any, values: List[Any]) -> None:
        values.append(self.to_wire(value))

    def decode_wire_values(self, values: Tuple[Any, ...], index: int, target: Any = None) -> Tuple[Any, int]:
        return self.from_wire(values[index]), index + 1


class BooleanCodec(StructValueCodec):
    def __init__(self) -> None:
        super().__init__("?")


class EnumCodec(StructValueCodec):
    def __init__(self, enum_type: Type[IntEnum]) -> None:
        super().__init__("i")
        self.enum_type = enum_type

    def to_wire(self, value: Any) -> int:
        return value.value if isinstance(value, self.enum_type) else int(value)

    def from_wire(self, value: int) -> IntEnum:
        return self.enum_type(value)


class BytesCodec(HLACodec):
    def __init__(self, signed_length: bool = True) -> None:
        self.length_struct = struct.Struct(">i" if signed_length else ">I")

    def encode(self, value: bytes) -> bytes:
        return self.length_struct.pack(len(value)) + value

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[bytes, int]:
        length = self.length_struct.unpack_from(b, offset)[0]
        offset += self.length_struct.size
        value = bytes(b[offset:offset + length])
        return value, offset + length


class StringCodec(BytesCodec):
    def __init__(self, encoding: str) -> None:
        super().__init__(signed_length=True)
        self.encoding = encoding

    def encode(self, value: str) -> bytes:
        b = value.encode(self.encoding)
        return self.length_struct.pack(len(b)) + b

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[str, int]:
        value, offset = super().decode_from(b, offset, target)
        return value.decode(self.encoding), offset


class ASCIICharCodec(HLACodec):
    fixed_size = 1
    fmt = "1s"

    def encode(self, value: bytes) -> bytes:
        if len(value) != 1:
            raise ValueError("HLAASCIIchar requires exactly one byte")
        return value

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[bytes, int]:
        return b[offset:offset + 1], offset + 1

    def append_wire_values(self, value: bytes, values: List[Any]) -> None:
        if len(value) != 1:
            raise ValueError("HLAASCIIchar requires exactly one byte")
        values.append(value)

    def decode_wire_values(self, values: Tuple[Any, ...], index: int, target: Any = None) -> Tuple[bytes, int]:
        return values[index], index + 1
