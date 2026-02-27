import struct
import xml.etree.ElementTree as ET
from typing import Any, Type, Union, List, Tuple

from .base import HLADataType
from ..xml_builder import FOMRegistry


class HLAvariableArray:
    data_type: Type[HLADataType]
    length_fmt: str = ">I"
    
    # 预计算的属性
    _endian: str
    _char: str
    _len_size: int

    def __init_subclass__(cls, **kwargs: Any):
        super().__init_subclass__(**kwargs)
        # 仅在子类（即被参数化的类）中执行计算
        if hasattr(cls, "data_type") and cls.data_type is not None:
            # 尝试从 data_type 获取 element_fmt，如果没有则默认设为 'i'
            fmt = getattr(cls.data_type, "element_fmt", "i")
            cls._endian = fmt[0] if fmt[0] in "<>" else ">"
            cls._char = fmt[-1]
            cls._len_size = struct.calcsize(cls.length_fmt)

    def __class_getitem__(cls, data_type: Type[HLADataType]) -> Type["HLAvariableArray"]:
        """
        创建一个绑定了具体 data_type 的子类
        """
        name = f"{data_type.__name__}Array"
        if name not in FOMRegistry.arrays:
            array_type = type(name, (cls,), {"data_type": data_type})
            FOMRegistry.arrays[array_type.__name__] = array_type
            return array_type
        else:
            return FOMRegistry.arrays[name]
    
    @classmethod
    def fom_register(cls: Type["HLAvariableArray"], root: ET.Element) -> None:
        node = ET.SubElement(root, "arrayData")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "dataType").text = cls.data_type.__name__
        ET.SubElement(node, "cardinality").text = "Dynamic"
        ET.SubElement(node, "encoding").text = "HLAvariableArray"

    @classmethod
    def encode(cls, value: Union[Tuple, List]) -> bytes:
        count = len(value)
        # 编码长度头
        header = struct.pack(cls.length_fmt, count)
        
        # 使用预计算的 _endian 和 _char 构造 body 格式
        body_fmt = f"{cls._endian}{count}{cls._char}"
        body = struct.pack(body_fmt, *value)
        
        return header + body

    @classmethod
    def decode(cls, b: bytes) -> List:
        # 使用预计算的 _len_size
        count = struct.unpack(cls.length_fmt, b[:cls._len_size])[0]
        
        body_fmt = f"{cls._endian}{count}{cls._char}"
        body_size = struct.calcsize(body_fmt)
        
        # 返回解析后的列表
        return list(struct.unpack(body_fmt, b[cls._len_size : cls._len_size + body_size]))