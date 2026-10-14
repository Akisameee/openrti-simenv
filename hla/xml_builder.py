import enum
import inspect
from dataclasses import fields
from typing import Dict, TypeVar, Callable, Optional, Union, Type, Set, Protocol, runtime_checkable
from pathlib import Path
from pydantic import BaseModel
from pydantic.fields import FieldInfo
import xml.etree.ElementTree as ET
from xml.dom import minidom

from .common import HLAClassRoot, HLAinteractionRoot, HLAobjectRoot

T = TypeVar("T", bound=BaseModel)


@runtime_checkable
class FOMRegisterable(Protocol):
    @classmethod
    def fom_register(cls, root: ET.Element) -> Optional[ET.Element]: ...


class FOMRegistry:
    records: Dict[str, Type[FOMRegisterable]] = {}
    objects: Dict[str, Type[FOMRegisterable]] = {}
    interactions: Dict[str, Type[FOMRegisterable]] = {}
    enums: Dict[str, Type[FOMRegisterable]] = {}
    arrays: Dict[str, Type[FOMRegisterable]] = {}
    variants: Dict[str, Type[FOMRegisterable]] = {}
    
    @classmethod
    def generate_xml(cls: "FOMRegistry", file_path: Path) -> None:
        fom_root = ET.Element("objectModel", {
            "xmlns": "http://standards.ieee.org/IEEE1516-2010",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:schemaLocation": "http://standards.ieee.org/IEEE1516-2010 http://standards.ieee.org/downloads/1516/1516.2-2010/IEEE1516-DIF-2010.xsd"
        })
        
        cls.generate_records(fom_root)
        cls.generate_variants(fom_root)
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
        for name, rec_model in cls.records.items():
            rec_model.fom_register(records_root)

    @classmethod
    def generate_variants(cls: "FOMRegistry", root: ET.Element) -> None:
        if not cls.variants: return
        variants_root = ET.SubElement(root, "variantRecordDataTypes")
        for name, variant_model in cls.variants.items():
            variant_model.fom_register(variants_root)

        
    @classmethod
    def generate_objects(cls: "FOMRegistry", root: ET.Element) -> None:
        if not cls.objects: return
        objects_root = ET.SubElement(root, "objects")
        object_class_root = ET.SubElement(objects_root, "objectClass")
        ET.SubElement(object_class_root, "name").text = "HLAobjectRoot"
        cls._generate_class_tree(
            object_class_root,
            cls.objects,
            HLAobjectRoot,
            "object",
        )

    @classmethod
    def generate_interactions(cls: "FOMRegistry", root: ET.Element) -> None:
        if not cls.interactions: return
        interactions_root = ET.SubElement(root, "interactions")
        interactions_class_root = ET.SubElement(interactions_root, "interactionClass")
        ET.SubElement(interactions_class_root, "name").text = "HLAinteractionRoot"
        cls._generate_class_tree(
            interactions_class_root,
            cls.interactions,
            HLAinteractionRoot,
            "interaction",
        )

    @classmethod
    def _generate_class_tree(
        cls: "FOMRegistry",
        root: ET.Element,
        models: Dict[str, Type[FOMRegisterable]],
        root_type: Type[HLAClassRoot],
        fom_type: str,
    ) -> None:
        generated: Set[str] = set()

        def add_children(parent_node: ET.Element, parent_type: Type[object]) -> None:
            for name, model in models.items():
                if name in generated:
                    continue
                if model.__hla_meta__.parent is not parent_type:
                    continue
                generated.add(name)
                node = model.fom_register(parent_node)
                if node is not None:
                    add_children(node, model)

        add_children(root, root_type)
        missing = set(models) - generated
        if missing:
            names = ", ".join(sorted(missing))
            raise ValueError(f"Unresolved HLA {fom_type} parent for: {names}")

    @classmethod
    def generate_enums(cls: "FOMRegistry", root: ET.Element) -> None:
        if not cls.enums: return
        enum_root = ET.SubElement(root, "enumeratedDataTypes")
        for name, enum_cls in cls.enums.items():
            enum_cls.fom_register(enum_root)
        
    @classmethod
    def generate_arrays(cls: "FOMRegistry", root: ET.Element) -> None:
        if not cls.arrays: return
        arr_root = ET.SubElement(root, "arrayDataTypes")
        for name, array_type in cls.arrays.items():
            array_type.fom_register(arr_root)
