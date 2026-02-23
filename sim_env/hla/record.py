from rti1516e import (
    RTIambassador,
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)
import struct
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, Optional, Set, Tuple, List, Any, ClassVar, Type, TypeVar

from .base import HLABaseModel
from .types import HLADataType, HLAPrimitiveDataType
from .annotation import HLARecordMetaField, HLARecordAttributeMetaField
from .xml_builder import FOMRegistry
    

class HLAFixedRecord(HLABaseModel):
    __hla_meta__: ClassVar[HLARecordMetaField]
    __hla_attr_metas__: ClassVar[Dict[str, HLARecordAttributeMetaField]]
    _handle: ClassVar[Optional[AttributeHandle]] = None

    @classmethod
    def __pydantic_init_subclass__(cls: Type["HLAFixedRecord"], **kwargs: Any):
        cls.fmt = ">" 
        cls.size = 0
        for attr_name, meta in cls.__hla_attr_metas__.items():
            data_type = meta.data_type
            if issubclass(data_type, HLAPrimitiveDataType):
                cls.fmt += data_type.fmt.lstrip("<>!@=") 
                cls.size += data_type.size
            else:
                raise ValueError(f"字段 {attr_name} 的 DataType 必须为 HLAPrimitiveDataType")
        FOMRegistry.records[cls.__name__] = cls
        super().__pydantic_init_subclass__(**kwargs)
    
    @classmethod
    def encode(cls, model: "HLAFixedRecord") -> bytes:
        # 按元数据的定义顺序，从 Pydantic 模型中提取值
        values = [getattr(model, attr_name) for attr_name in cls.__hla_attr_metas__]
        return struct.pack(cls.fmt, *values)

    @classmethod
    def decode(cls, b: bytes, target: "HLAFixedRecord" = None) -> "HLAFixedRecord":
        # struct.unpack 返回的是 tuple
        unpacked_values = struct.unpack(cls.fmt, b[:cls.size])
        
        # 将解包出的值与字段名重新打包成字典
        kwargs = dict(zip(cls.__hla_attr_metas__.keys(), unpacked_values))
        
        if target is not None:
            for k, v in kwargs.items():
                setattr(target, k, v)
            return target
        else:
            return cls(**kwargs)

    @classmethod
    def fom_register(
        cls: Type["HLAFixedRecord"],
        root: ET.Element
    ) -> None:
        node = ET.SubElement(root, "fixedRecord")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "encoding").text = cls.__hla_meta__.encoding
        for name, meta_field in cls.__hla_attr_metas__.items():
            attr = ET.SubElement(node, "field")
            ET.SubElement(attr, "name").text = name
            ET.SubElement(attr, "dataType").text = meta_field.data_type.__name__

    @classmethod
    def rti_register(
        cls: Type["HLAFixedRecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._handle