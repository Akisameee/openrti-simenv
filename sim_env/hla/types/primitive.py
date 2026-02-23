import struct
from enum import IntEnum, StrEnum
from pydantic import BaseModel
from typing import Any, List, Tuple, Union, Protocol, Type, runtime_checkable
    
from .base import HLADataType


class HLAPrimitiveDataType:
    fmt: str
    size: int

    @classmethod
    def __init_subclass__(cls, **kwargs: Any):
        super().__init_subclass__(**kwargs)
        cls.size = struct.calcsize(cls.fmt)

    @classmethod
    def encode(cls, value: Any) -> bytes:
        return struct.pack(cls.fmt, value)
    
    @classmethod
    def decode(cls, b: bytes) -> Any:
        return struct.unpack(cls.fmt, b[:cls.size])[0]

# ==========================================
# Primitive Data Types
# ==========================================

class HLAASCIIchar(HLAPrimitiveDataType): fmt = ">c"
class HLAunicodeChar(HLAPrimitiveDataType): fmt = ">H"
class HLAboolean(HLAPrimitiveDataType): fmt = ">?"
class HLAbyte(HLAPrimitiveDataType): fmt = ">b"
class HLAoctet(HLAPrimitiveDataType): fmt = ">B"
class HLAoctetPairBE(HLAPrimitiveDataType): fmt = ">2s"
class HLAoctetPairLE(HLAPrimitiveDataType): fmt = "<2s"

class HLAinteger16BE(HLAPrimitiveDataType): fmt = ">h"
class HLAinteger16LE(HLAPrimitiveDataType): fmt = "<h"
class HLAinteger32BE(HLAPrimitiveDataType): fmt = ">i"
class HLAinteger32LE(HLAPrimitiveDataType): fmt = "<i"
class HLAinteger64BE(HLAPrimitiveDataType): fmt = ">q"
class HLAinteger64LE(HLAPrimitiveDataType): fmt = "<q"

class HLAfloat32BE(HLAPrimitiveDataType): fmt = ">f"
class HLAfloat32LE(HLAPrimitiveDataType): fmt = "<f"
class HLAfloat64BE(HLAPrimitiveDataType): fmt = ">d"
class HLAfloat64LE(HLAPrimitiveDataType): fmt = "<d"


class HLAStringDataType:
    encoding: str
    length_fmt: str
    len_size: int

    @classmethod
    def __init_subclass__(cls, **kwargs: Any):
        super().__init_subclass__(**kwargs)
        cls.len_size = struct.calcsize(cls.length_fmt)

    @classmethod
    def encode(cls, value: str) -> bytes:
        encoded_str = value.encode(cls.encoding)
        # 按照 HLA 规范，字符串通常包含一个记录长度的整型头
        return struct.pack(cls.length_fmt, len(encoded_str)) + encoded_str

    @classmethod
    def decode(cls, b: bytes) -> str:
        str_len = struct.unpack(cls.length_fmt, b[:cls.len_size])[0]
        return b[cls.len_size : cls.len_size + str_len].decode(cls.encoding)

# ==========================================
# 2. 字符串类型 (Strings)
# ==========================================
# OpenRTI 的字符串在网络传输时通常是一个 32位整型的长度 + 字符数组
class HLAASCIIstring(HLAStringDataType): encoding = "ascii"; length_fmt = ">i"
class HLAunicodeString(HLAStringDataType): encoding = "utf-16-be"; length_fmt = ">i"


# class VariableArrayDataType(HLADataType):
#     element_fmt: str
#     length_fmt: str
#     len_size: int
#     endian: str
#     char: str

#     @classmethod
#     def __init_subclass__(cls, **kwargs: Any):
#         super().__init_subclass__(**kwargs)
#         cls.len_size = struct.calcsize(cls.length_fmt)
#         cls.endian = cls.element_fmt[0] if cls.element_fmt[0] in "<>" else ">"
#         cls.char = cls.element_fmt[-1]

#     @classmethod
#     def encode(cls, value: Union[Tuple, List]) -> bytes:
#         count = len(value)
#         header = struct.pack(cls.length_fmt, count)
#         body_fmt = f"{cls.endian}{count}{cls.char}"
#         body = struct.pack(body_fmt, *value)
#         return header + body

#     @classmethod
#     def decode(cls, b: bytes) -> List:
#         count = struct.unpack(cls.length_fmt, b[:cls.len_size])[0]
#         body_fmt = f"{cls.endian}{count}{cls.char}"
#         body_size = struct.calcsize(body_fmt)
#         return list(struct.unpack(body_fmt, b[cls.len_size : cls.len_size + body_size]))


# # 变长数组 (对应 C++ 里的 Vecf, Vecd)
# # C++ 里写了 size 17，可能是初始容量或者特定测试用例，本质上是变长
# VecfDataType     = VariableArrayDataType("<f", length_fmt=">i") 
# VecdDataType     = VariableArrayDataType("<d", length_fmt=">i")

# # ==========================================
# # 4. 定长记录/结构体 (Fixed Records)
# # ==========================================
# # 纯同构元素的 Record (无 padding 问题)，等同于定长数组的用法
# GeodfDataType    = FixedRecordDataType("<3f")  # 3 个 float32LE
# GeoddDataType    = FixedRecordDataType("<3d")  # 3 个 float64LE

# # 【重要：内存对齐问题】
# # StructAlignDataType: float32LE (4 bytes) + float64LE (8 bytes)
# # 在 HLA 1516e 编码规范中，元素需在其自然边界对齐。
# # float64 必须在 8 字节边界对齐，而前面的 float32 只占了 4 字节，
# # 因此中间必须插入 4 字节的 Padding (在 python struct 中用 '4x' 表示)。
# StructAlignDataType = FixedRecordDataType("<f 4x d")
