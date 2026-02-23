import enum
import inspect
from dataclasses import fields
from typing import Dict, TypeVar, Callable, Optional, Union, Type, Set, Protocol, runtime_checkable
from pathlib import Path
from pydantic import BaseModel
from pydantic.fields import FieldInfo
import xml.etree.ElementTree as ET
from xml.dom import minidom

from .base import HLABaseModel

T = TypeVar("T", bound=BaseModel)


@runtime_checkable
class FOMRegisterable(Protocol):
    @classmethod
    def fom_register(cls, root: ET.Element) -> None: ...


class FOMRegistry:
    records: Dict[str, Type[FOMRegisterable]] = {}
    objects: Dict[str, Type[FOMRegisterable]] = {}
    interactions: Dict[str, Type[FOMRegisterable]] = {}
    enums: Dict[str, FOMRegisterable] = {}
    arrays = {}
    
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
    

    @classmethod
    def generate_records(cls: "FOMRegistry", root: ET.Element) -> None:
        records_root = ET.SubElement(root, "fixedRecordDataTypes")
        for rec_name, rec_model in cls.records.items():
            rec_model.fom_register(records_root)

        
    @classmethod
    def generate_objects(cls: "FOMRegistry", root: ET.Element) -> None:
        objects_root = ET.SubElement(root, "objects")
        object_class_root = ET.SubElement(objects_root, "objectClass")
        ET.SubElement(object_class_root, "name").text = "HLAobjectRoot"

        for obj_name, obj_model in cls.objects.items():
            obj_model.fom_register(object_class_root)

    @classmethod
    def generate_interactions(cls: "FOMRegistry", root: ET.Element) -> None:
        interactions_root = ET.SubElement(root, "interactions")
        interactions_class_root = ET.SubElement(interactions_root, "interactionClass")
        ET.SubElement(interactions_class_root, "name").text = "HLAinteractionRoot"
        
        for inter_name, inter_model in cls.interactions.items():
            inter_model.fom_register(interactions_class_root)
            # interactions_class = ET.SubElement(interactions_class_root, "interactionClass")
            # ET.SubElement(interactions_class, "name").text = inter_name
            # ET.SubElement(interactions_class, "sharing").text = "PublishSubscribe"
            # for field_name, field_info in inter_fields.items():
            #     actual_type, meta = parse_field_type(field_info.annotation)
            #     param = ET.SubElement(interactions_class, "parameter")
            #     ET.SubElement(param, "name").text = field_name
            #     ET.SubElement(param, "dataType").text = cls.get_hla_type(actual_type)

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