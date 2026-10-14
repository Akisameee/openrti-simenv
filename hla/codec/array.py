import struct
from typing import Any, List, Tuple, Type

from .common import HLACodec


class VariableArrayCodec(HLACodec):
    length_struct = struct.Struct(">i")

    def __init__(self, array_type: Type[Any], item_codec: HLACodec) -> None:
        self.array_type = array_type
        self.item_codec = item_codec
        self.container_type = getattr(array_type, "_container_type", None) or list

    def encode(self, value: List[Any]) -> bytes:
        chunks = [self.length_struct.pack(len(value))]
        chunks.extend(self.item_codec.encode(item) for item in value)
        return b"".join(chunks)

    def decode_from(self, b: bytes, offset: int = 0, target: Any = None) -> Tuple[List[Any], int]:
        length = self.length_struct.unpack_from(b, offset)[0]
        offset += self.length_struct.size
        items = []
        for idx in range(length):
            item_target = target[idx] if isinstance(target, list) and idx < len(target) else None
            item, offset = self.item_codec.decode_from(b, offset, item_target)
            items.append(item)
        return self.container_type(items), offset
