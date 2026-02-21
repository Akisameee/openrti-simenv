import enum
import inspect
from dataclasses import fields
from typing import get_origin, get_args, Annotated, Literal, Dict, TypeVar, Callable, Optional, Union, Type, Set
from pathlib import Path
from pydantic import BaseModel
from pydantic.fields import FieldInfo
import xml.etree.ElementTree as ET
from xml.dom import minidom

from .annotation import (
    FOMObjectClass,
    FOMInteractionClass,
    FOMRecordData,
    FOMAttribute,
    FOMParameter
)

TYPE_MAP = {
    int: "HLAinteger32BE",
    float: "HLAfloat64BE",
    str: "HLAunicodeString",
    bytes: "HLAopaqueData"
}

T = TypeVar("T", bound=BaseModel)

class FOMRegistry:
    records: Dict[str, Dict[str, FieldInfo]] = {}
    objects: Dict[str, Dict[str, FieldInfo]] = {}
    interactions: Dict[str, Dict[str, FieldInfo]] = {}
    enums: Dict[str, enum.Enum] = {}
    arrays = {}

    @classmethod
    def register_record(
        cls,
        
        exclude: Set[str] = None
    ) -> Callable[[T], T]:
        def wrapper(model: T) -> T:
            cls.records[model.__name__] = {
                name: info for name, info in model.__pydantic_fields__.items()
                if not exclude or name not in exclude
            }
            return model
        return wrapper
    
    @classmethod
    def register_object(cls, exclude: Set[str] = None) -> Callable[[T], T]:
        def wrapper(model: T) -> T:
            cls.objects[model.__name__] = {
                name: info for name, info in model.__pydantic_fields__.items()
                if not exclude or name not in exclude
            }
            return model
        return wrapper
    
    @classmethod
    def register_interaction(cls, exclude: Set[str] = None) -> Callable[[T], T]:
        def wrapper(model: T) -> T:
            cls.interactions[model.__name__] = {
                name: info for name, info in model.__pydantic_fields__.items()
                if not exclude or name not in exclude
            }
            return model
        return wrapper
    
    @classmethod
    def generate_xml(cls: "FOMRegistry", file_path: Path) -> None:
        fom_root = ET.Element("objectModel", {
            "xmlns": "http://standards.ieee.org/IEEE1516-2010",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:schemaLocation": "http://standards.ieee.org/IEEE1516-2010 http://standards.ieee.org/downloads/1516/1516.2-2010/IEEE1516-DIF-2010.xsd"
        })
        
        cls.generate_records(fom_root)
        cls.generate_objects(fom_root)
        cls.generate_interactions(fom_root)

        datatypes_root = ET.SubElement(fom_root, "dataTypes")
        cls.generate_enums(datatypes_root)
        cls.generate_arrays(datatypes_root)
        
        xml_str = minidom.parseString(ET.tostring(fom_root)).toprettyxml(indent="    ")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(xml_str)
    
    @staticmethod
    def get_hla_type(py_type: Type) -> str:
        # 1. 处理基础类型
        if py_type in TYPE_MAP:
            return TYPE_MAP[py_type]
        
        # 2. 处理 Enum
        if inspect.isclass(py_type) and issubclass(py_type, enum.Enum):
            FOMRegistry.enums[py_type.__name__] = py_type
            return py_type.__name__
        
        # 3. 处理 List (Array)
        origin = get_origin(py_type)
        if origin is list:
            item_type = get_args(py_type)[0]
            item_hla_name = FOMRegistry.get_hla_type(item_type)
            array_name = f"{item_hla_name}Array"
            FOMRegistry.arrays[array_name] = item_hla_name
            return array_name
        
        if isinstance(py_type, BaseModel) or issubclass(py_type, BaseModel):
            if py_type.__name__ in FOMRegistry.records:
                return py_type.__name__
            else:
                raise ValueError(f"BaseModel 类型未注册为 Record: {py_type.__name__}")
            
        raise ValueError(f"不支持的变量类型: {py_type}")

    @classmethod
    def generate_records(cls: "FOMRegistry", root: ET.Element) -> None:
        records_root = ET.SubElement(root, "fixedRecordDataTypes")

        for rec_name, rec_fields in cls.records.items():
            record_class_node = ET.SubElement(records_root, "fixedRecord")
            ET.SubElement(record_class_node, "name").text = rec_name
            ET.SubElement(record_class_node, "encoding").text = "HLAfixedRecord"
            
            for field_name, field_info in rec_fields.items():
                actual_type, meta = parse_field_type(field_info.annotation)
                
                attr = ET.SubElement(record_class_node, "field")
                ET.SubElement(attr, "name").text = field_name
                ET.SubElement(attr, "dataType").text = cls.get_hla_type(actual_type)

    @classmethod
    def generate_objects(cls: "FOMRegistry", root: ET.Element) -> None:
        objects_root = ET.SubElement(root, "objects")
        object_class_root = ET.SubElement(objects_root, "objectClass")
        ET.SubElement(object_class_root, "name").text = "HLAobjectRoot"

        for obj_name, obj_fields in cls.objects.items():
            object_class_node = ET.SubElement(object_class_root, "objectClass")
            ET.SubElement(object_class_node, "name").text = obj_name
            
            for field_name, field_info in obj_fields.items():
                actual_type, meta = parse_field_type(field_info.annotation)
                if not meta: continue
                
                attr = ET.SubElement(object_class_node, "attribute")
                ET.SubElement(attr, "name").text = field_name
                ET.SubElement(attr, "dataType").text = cls.get_hla_type(actual_type)
                
                # 如果提供了 Annotation，则使用它，否则使用默认值
                config = meta if isinstance(meta, FOMAttribute) else FOMAttribute()
                ET.SubElement(attr, "updateType").text = config.update_type
                ET.SubElement(attr, "ownership").text = config.ownership
                ET.SubElement(attr, "sharing").text = config.sharing
                ET.SubElement(attr, "transportation").text = config.transportation
                ET.SubElement(attr, "order").text = config.order

    @classmethod
    def generate_interactions(cls: "FOMRegistry", root: ET.Element) -> None:
        interactions_root = ET.SubElement(root, "interactions")
        interactions_class_root = ET.SubElement(interactions_root, "interactionClass")
        ET.SubElement(interactions_class_root, "name").text = "HLAinteractionRoot"
        
        for inter_name, inter_fields in cls.interactions.items():
            interactions_class = ET.SubElement(interactions_class_root, "interactionClass")
            ET.SubElement(interactions_class, "name").text = inter_name
            ET.SubElement(interactions_class, "sharing").text = "PublishSubscribe"
            for field_name, field_info in inter_fields.items():
                actual_type, meta = parse_field_type(field_info.annotation)
                param = ET.SubElement(interactions_class, "parameter")
                ET.SubElement(param, "name").text = field_name
                ET.SubElement(param, "dataType").text = cls.get_hla_type(actual_type)

    @classmethod
    def generate_enums(cls: "FOMRegistry", root: ET.Element) -> None:
        if cls.enums:
            enum_root = ET.SubElement(root, "enumeratedDataTypes")
            for name, enum_cls in cls.enums.items():
                ed = ET.SubElement(enum_root, "enumeratedData")
                ET.SubElement(ed, "name").text = name
                ET.SubElement(ed, "representation").text = "HLAinteger32BE"
                for member in enum_cls:
                    enum_node = ET.SubElement(ed, "enumerator")
                    ET.SubElement(enum_node, "name").text = member.name
                    ET.SubElement(enum_node, "value").text = str(member.value)
        
    @classmethod
    def generate_arrays(cls: "FOMRegistry", root: ET.Element) -> None:
        if cls.arrays:
            arr_root = ET.SubElement(root, "arrayDataTypes")
            for arr_name, item_hla in cls.arrays.items():
                ad = ET.SubElement(arr_root, "arrayData")
                ET.SubElement(ad, "name").text = arr_name
                ET.SubElement(ad, "dataType").text = item_hla
                ET.SubElement(ad, "cardinality").text = "Dynamic"
                ET.SubElement(ad, "encoding").text = "HLAvariableArray"

def register_fom(fom_type: Literal["object", "interaction", "record"]) -> Callable[[T], T]:
    def wrapper(cls: T) -> T:
        if fom_type == "record":
            FOMRegistry.records[cls.__name__] = cls
        elif fom_type == "object":
            FOMRegistry.objects[cls.__name__] = cls
        else:
            FOMRegistry.interactions[cls.__name__] = cls
        return cls
    return wrapper

def parse_field_type(field_type) -> tuple[type, Optional[Union[FOMAttribute, FOMParameter]]]:
    """解析类型，提取 (原始类型, FOMAnnotation)"""
    metadata = None
    actual_type = field_type
    
    # 如果使用了 Annotated[type, metadata]
    if get_origin(field_type) is Annotated:
        args = get_args(field_type)
        actual_type = args[0]
        # 寻找我们定义的 FOMAnnotation 实例
        for arg in args[1:]:
            if isinstance(arg, (FOMAttribute, FOMParameter)):
                metadata = arg
                break
    return actual_type, metadata
