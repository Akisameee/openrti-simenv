import enum
import inspect
from dataclasses import dataclass, fields, is_dataclass
from typing import List, Literal, get_origin, get_args, Type, Union, Any
import xml.etree.ElementTree as ET
from xml.dom import minidom

# HLA 标准类型映射
TYPE_MAP = {
    int: "HLAinteger32BE",
    float: "HLAfloat64BE",
    str: "HLAunicodeString",
    bytes: "HLAopaqueData"
}

from dataclasses import dataclass
from typing import Optional, Annotated, Literal

@dataclass
class FOMAttribute:
    """用于 objectClass 的属性标注"""
    update_type: Literal["Static", "Periodic", "Conditional"] = "Static"
    ownership: Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"] = "Divest"
    sharing: Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"] = "PublishSubscribe"
    transportation: str = "HLAreliable"
    order: str = "TimeStamp"

@dataclass
class FOMParameter:
    """用于 interactionClass 的参数标注"""
    # Interaction 参数通常比较简单，主要是名称和类型
    pass

class FOMRegistry:
    objects = []
    interactions = []
    enums = {}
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
        
    return "HLAopaqueData" # 默认


def generate_fom_xml(file_name="MyFOM.xml"):
    root = ET.Element("objectModel", {
        "xmlns": "http://standards.ieee.org/IEEE1516-2010",
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "xsi:schemaLocation": "http://standards.ieee.org/IEEE1516-2010 http://standards.ieee.org/downloads/1516/1516.2-2010/IEEE1516-DIF-2010.xsd"
    })
    
    # --- Objects ---
    objs_root = ET.SubElement(root, "objects")
    root_class = ET.SubElement(objs_root, "objectClass")
    ET.SubElement(root_class, "name").text = "HLAobjectRoot"
    
    for obj in FOMRegistry.objects:
        oc = ET.SubElement(root_class, "objectClass")
        ET.SubElement(oc, "name").text = obj["name"]
        for f in fields(obj["cls"]):
            attr = ET.SubElement(oc, "attribute")
            ET.SubElement(attr, "name").text = f.name
            ET.SubElement(attr, "dataType").text = get_hla_type(f.type)
            # 默认填充一些 HLA 必填字段
            ET.SubElement(attr, "updateType").text = "Static"
            ET.SubElement(attr, "sharing").text = "PublishSubscribe"
            ET.SubElement(attr, "transportation").text = "HLAreliable"
            ET.SubElement(attr, "order").text = "TimeStamp"

    # --- Interactions ---
    inters_root = ET.SubElement(root, "interactions")
    root_inter = ET.SubElement(inters_root, "interactionClass")
    ET.SubElement(root_inter, "name").text = "HLAinteractionRoot"
    
    for inter in FOMRegistry.interactions:
        ic = ET.SubElement(root_inter, "interactionClass")
        ET.SubElement(ic, "name").text = inter["name"]
        ET.SubElement(ic, "sharing").text = "PublishSubscribe"
        for f in fields(inter["cls"]):
            param = ET.SubElement(ic, "parameter")
            ET.SubElement(param, "name").text = f.name
            ET.SubElement(param, "dataType").text = get_hla_type(f.type)

    # --- DataTypes (Enums & Arrays) ---
    dt = ET.SubElement(root, "dataTypes")
    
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
    xml_str = minidom.parseString(ET.tostring(root)).toprettyxml(indent="    ")
    with open(file_name, "w", encoding="utf-8") as f:
        f.write(xml_str)