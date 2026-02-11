import enum
import inspect
from dataclasses import fields
from typing import get_origin, get_args, Annotated, Literal, Dict
import xml.etree.ElementTree as ET
from xml.dom import minidom

from .annotation import FOMAttribute, FOMParameter

TYPE_MAP = {
    int: "HLAinteger32BE",
    float: "HLAfloat64BE",
    str: "HLAunicodeString",
    bytes: "HLAopaqueData"
}

class FOMRegistry:
    objects = []
    interactions = []
    enums: Dict[str, enum.Enum] = {}
    arrays = {}

def fom(fom_type: Literal["object", "interaction"]):
    def wrapper(cls):
        # 将类及其元数据存入注册表
        entry = {"cls": cls, "name": cls.__name__}
        if fom_type == "object":
            FOMRegistry.objects.append(entry)
        else:
            FOMRegistry.interactions.append(entry)
        return cls
    return wrapper

def parse_field_type(field_type):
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

def get_hla_type(py_type):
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
        item_hla_name = get_hla_type(item_type)
        array_name = f"{item_hla_name}Array"
        FOMRegistry.arrays[array_name] = item_hla_name
        return array_name
        
    raise ValueError(f"Unsupported type for HLA mapping: {py_type}")

def generate_fom_xml(file_name="MyFOM.xml"):
    fom_root = ET.Element(
        "objectModel",
        {"xmlns": "http://standards.ieee.org/IEEE1516-2010"}
    )
    
    # --- Objects 部分 ---
    objects_root = ET.SubElement(fom_root, "objects")
    object_class_root = ET.SubElement(objects_root, "objectClass")
    ET.SubElement(object_class_root, "name").text = "HLAobjectRoot"

    for entry in FOMRegistry.objects:
        object_class_node = ET.SubElement(object_class_root, "objectClass")
        ET.SubElement(object_class_node, "name").text = entry["name"]
        
        for f in fields(entry["cls"]):
            actual_type, meta = parse_field_type(f.type)
            
            attr = ET.SubElement(object_class_node, "attribute")
            ET.SubElement(attr, "name").text = f.name
            ET.SubElement(attr, "dataType").text = get_hla_type(actual_type)
            
            # 如果提供了 Annotation，则使用它，否则使用默认值
            config = meta if isinstance(meta, FOMAttribute) else FOMAttribute()
            ET.SubElement(attr, "updateType").text = config.update_type
            ET.SubElement(attr, "ownership").text = config.ownership
            ET.SubElement(attr, "sharing").text = config.sharing
            ET.SubElement(attr, "transportation").text = config.transportation
            ET.SubElement(attr, "order").text = config.order

    # --- Interactions 部分 (同理处理 Parameter) ---
    interactions_root = ET.SubElement(fom_root, "interactions")
    interactions_class_root = ET.SubElement(interactions_root, "interactionClass")
    ET.SubElement(interactions_class_root, "name").text = "HLAinteractionRoot"
    
    for inter in FOMRegistry.interactions:
        interactions_class = ET.SubElement(interactions_class_root, "interactionClass")
        ET.SubElement(interactions_class, "name").text = inter["name"]
        ET.SubElement(interactions_class, "sharing").text = "PublishSubscribe"
        for f in fields(inter["cls"]):
            actual_type, meta = parse_field_type(f.type)
            
            param = ET.SubElement(interactions_class, "parameter")
            ET.SubElement(param, "name").text = f.name
            ET.SubElement(param, "dataType").text = get_hla_type(actual_type)
            # config = meta if isinstance(meta, FOMParameter) else FOMParameter()

    # --- DataTypes (Enums & Arrays) ---
    dt = ET.SubElement(fom_root, "dataTypes")
    
    # 生成 EnumeratedDataTypes
    if FOMRegistry.enums:
        enum_root = ET.SubElement(dt, "enumeratedDataTypes")
        for name, cls in FOMRegistry.enums.items():
            ed = ET.SubElement(enum_root, "enumeratedData")
            ET.SubElement(ed, "name").text = name
            ET.SubElement(ed, "representation").text = "HLAinteger32BE"
            for member in cls:
                enum_node = ET.SubElement(ed, "enumerator")
                ET.SubElement(enum_node, "name").text = member.name
                ET.SubElement(enum_node, "value").text = str(member.value)

    # 生成 ArrayDataTypes
    if FOMRegistry.arrays:
        arr_root = ET.SubElement(dt, "arrayDataTypes")
        for arr_name, item_hla in FOMRegistry.arrays.items():
            ad = ET.SubElement(arr_root, "arrayData")
            ET.SubElement(ad, "name").text = arr_name
            ET.SubElement(ad, "dataType").text = item_hla
            ET.SubElement(ad, "cardinality").text = "Dynamic"
            ET.SubElement(ad, "encoding").text = "HLAvariableArray"

    # 保存文件
    xml_str = minidom.parseString(ET.tostring(fom_root)).toprettyxml(indent="    ")
    with open(file_name, "w", encoding="utf-8") as f:
        f.write(xml_str)