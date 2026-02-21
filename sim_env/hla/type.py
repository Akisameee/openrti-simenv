import struct
from typing import Any, List, Tuple, Union, Protocol

class HLADataType(Protocol):
    def encode(self, value: Any) -> bytes:
        raise NotImplementedError
    def decode(self, b: bytes) -> Any:
        raise NotImplementedError


class PrimitiveDataType(HLADataType):
    def __init__(self, fmt: str):
        self.fmt = fmt
        self.size = struct.calcsize(fmt)

    def encode(self, value: Any) -> bytes:
        return struct.pack(self.fmt, value)

    def decode(self, b: bytes) -> Any:
        return struct.unpack(self.fmt, b[:self.size])[0]


class HLAStringDataType(HLADataType):
    def __init__(self, encoding: str, length_fmt: str = ">i"):
        self.encoding = encoding
        self.length_fmt = length_fmt
        self.len_size = struct.calcsize(length_fmt)

    def encode(self, value: str) -> bytes:
        encoded_str = value.encode(self.encoding)
        # 按照 HLA 规范，字符串通常包含一个记录长度的整型头
        return struct.pack(self.length_fmt, len(encoded_str)) + encoded_str

    def decode(self, b: bytes) -> str:
        str_len = struct.unpack(self.length_fmt, b[:self.len_size])[0]
        return b[self.len_size : self.len_size + str_len].decode(self.encoding)


class FixedArrayDataType(HLADataType):
    def __init__(self, element_fmt: str, size: int):
        # 例如: element_fmt=">f", size=3 -> self.fmt=">3f"
        endian = element_fmt[0] if element_fmt[0] in "<>" else ">"
        char = element_fmt[-1]
        self.fmt = f"{endian}{size}{char}"
        self.size = struct.calcsize(self.fmt)

    def encode(self, value: Union[Tuple, List]) -> bytes:
        return struct.pack(self.fmt, *value)

    def decode(self, b: bytes) -> Tuple:
        return struct.unpack(self.fmt, b[:self.size])


class VariableArrayDataType(HLADataType):
    def __init__(self, element_fmt: str, length_fmt: str = ">i"):
        self.element_fmt = element_fmt
        self.length_fmt = length_fmt
        self.len_size = struct.calcsize(length_fmt)
        self.endian = element_fmt[0] if element_fmt[0] in "<>" else ">"
        self.char = element_fmt[-1]

    def encode(self, value: Union[Tuple, List]) -> bytes:
        count = len(value)
        header = struct.pack(self.length_fmt, count)
        body_fmt = f"{self.endian}{count}{self.char}"
        body = struct.pack(body_fmt, *value)
        return header + body

    def decode(self, b: bytes) -> List:
        count = struct.unpack(self.length_fmt, b[:self.len_size])[0]
        body_fmt = f"{self.endian}{count}{self.char}"
        body_size = struct.calcsize(body_fmt)
        return list(struct.unpack(body_fmt, b[self.len_size : self.len_size + body_size]))


class FixedRecordDataType(HLADataType):
    def __init__(self, fmt: str):
        # 这里的 fmt 是已经计算好 padding (x) 的完整 struct 格式字符串
        self.fmt = fmt
        self.size = struct.calcsize(fmt)

    def encode(self, value: Union[Tuple, List]) -> bytes:
        return struct.pack(self.fmt, *value)

    def decode(self, b: bytes) -> Tuple:
        return struct.unpack(self.fmt, b[:self.size])
    

# ==========================================
# 1. 基本数据类型 (Primitives)
# ==========================================
HLAASCIIchar     = PrimitiveDataType(">c")  # 通常用单字符 bytes 表示
HLAunicodeChar   = PrimitiveDataType(">H")  # UTF-16 字符通常占 2 字节
HLAboolean       = PrimitiveDataType(">?")  # C++ bool 占 1 字节
HLAbyte          = PrimitiveDataType(">b")  # 有符号 1 字节
HLAoctet         = PrimitiveDataType(">B")  # 无符号 1 字节
HLAoctetPairBE   = PrimitiveDataType(">2s") # 2 字节大端
HLAoctetPairLE   = PrimitiveDataType("<2s") # 2 字节小端

HLAinteger16BE   = PrimitiveDataType(">h")
HLAinteger16LE   = PrimitiveDataType("<h")
HLAinteger32BE   = PrimitiveDataType(">i")
HLAinteger32LE   = PrimitiveDataType("<i")
HLAinteger64BE   = PrimitiveDataType(">q")
HLAinteger64LE   = PrimitiveDataType("<q")

HLAfloat32BE     = PrimitiveDataType(">f")
HLAfloat32LE     = PrimitiveDataType("<f")
HLAfloat64BE     = PrimitiveDataType(">d")
HLAfloat64LE     = PrimitiveDataType("<d")

# ==========================================
# 2. 字符串类型 (Strings)
# ==========================================
# OpenRTI 的字符串在网络传输时通常是一个 32位整型的长度 + 字符数组
HLAASCIIstring   = HLAStringDataType(encoding="ascii", length_fmt=">i")
HLAunicodeString = HLAStringDataType(encoding="utf-16-be", length_fmt=">i")

# ==========================================
# 3. 数组类型 (Arrays)
# ==========================================
# 固定长度数组 (对应 C++ 里的 Vec3f, Vec3d)
Vec3fDataType    = FixedArrayDataType(">f", 3)
Vec3dDataType    = FixedArrayDataType(">d", 3)

# 变长数组 (对应 C++ 里的 Vecf, Vecd)
# C++ 里写了 size 17，可能是初始容量或者特定测试用例，本质上是变长
VecfDataType     = VariableArrayDataType("<f", length_fmt=">i") 
VecdDataType     = VariableArrayDataType("<d", length_fmt=">i")

# ==========================================
# 4. 定长记录/结构体 (Fixed Records)
# ==========================================
# 纯同构元素的 Record (无 padding 问题)，等同于定长数组的用法
GeodfDataType    = FixedRecordDataType("<3f")  # 3 个 float32LE
GeoddDataType    = FixedRecordDataType("<3d")  # 3 个 float64LE

# 【重要：内存对齐问题】
# StructAlignDataType: float32LE (4 bytes) + float64LE (8 bytes)
# 在 HLA 1516e 编码规范中，元素需在其自然边界对齐。
# float64 必须在 8 字节边界对齐，而前面的 float32 只占了 4 字节，
# 因此中间必须插入 4 字节的 Padding (在 python struct 中用 '4x' 表示)。
StructAlignDataType = FixedRecordDataType("<f 4x d")