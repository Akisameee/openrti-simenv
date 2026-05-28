from rti1516e import (
    RTIambassador,
    ObjectClassHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Any, ClassVar, Type

from .base import HLABaseModel
from .annotation import (
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAVariantAlternativeAnnotation,
    HLAVariantRecordAnnotation,
)
from .xml_builder import FOMRegistry
from .codec.base import HLACodec
from .codec.compiler import compile_codec
    

class HLAFixedRecord(HLABaseModel):
    __hla_meta__: ClassVar[HLARecordAnnotation]
    __hla_attr_metas__: ClassVar[Dict[str, HLARecordFieldAnnotation]]
    _handle: ClassVar[Optional[AttributeHandle]] = None
    _hla_codec: ClassVar[HLACodec]

    @classmethod
    def __pydantic_init_subclass__(cls: Type["HLAFixedRecord"], **kwargs: Any):
        super().__pydantic_init_subclass__(**kwargs)
        cls._hla_codec = compile_codec(cls)
        FOMRegistry.records[cls.__name__] = cls
    
    @classmethod
    def encode(cls, model: "HLAFixedRecord") -> bytes:
        return cls._hla_codec.encode(model)

    @classmethod
    def decode(cls, b: bytes, target: "HLAFixedRecord" = None) -> "HLAFixedRecord":
        return cls._hla_codec.decode(b, target=target)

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
            if meta_field.semantics:
                ET.SubElement(attr, "semantics").text = meta_field.semantics

    @classmethod
    def rti_register(
        cls: Type["HLAFixedRecord"],
        rti: RTIambassador,
        object_cls_handle: ObjectClassHandle
    ) -> AttributeHandle:
        cls._handle = rti.getAttributeHandle(object_cls_handle, cls.__name__)
        return cls._handle


class HLAVariantRecord(HLABaseModel):
    __hla_meta__: ClassVar[HLAVariantRecordAnnotation]
    __hla_variant_meta__: ClassVar[HLAVariantRecordAnnotation]
    __hla_alternatives__: ClassVar[Dict[Any, HLAVariantAlternativeAnnotation]] = {}
    _hla_codec: ClassVar[HLACodec]

    discriminant: Any
    value: Any

    @classmethod
    def __pydantic_init_subclass__(cls: Type["HLAVariantRecord"], **kwargs: Any):
        super().__pydantic_init_subclass__(**kwargs)
        cls.__hla_variant_meta__ = cls.__hla_meta__
        cls._hla_codec = compile_codec(cls)
        FOMRegistry.variants[cls.__name__] = cls

    @classmethod
    def encode(cls, model: "HLAVariantRecord") -> bytes:
        return cls._hla_codec.encode(model)

    @classmethod
    def decode(cls, b: bytes, target: "HLAVariantRecord" = None) -> "HLAVariantRecord":
        return cls._hla_codec.decode(b, target=target)

    @staticmethod
    def _alternative_enumerator(discriminant: Any, alternative: HLAVariantAlternativeAnnotation) -> str:
        if alternative.enumerator:
            return alternative.enumerator
        return getattr(discriminant, "name", str(discriminant))

    @classmethod
    def fom_register(
        cls: Type["HLAVariantRecord"],
        root: ET.Element
    ) -> None:
        node = ET.SubElement(root, "variantRecord")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "discriminant").text = cls.__hla_variant_meta__.discriminant
        ET.SubElement(node, "dataType").text = cls.__hla_variant_meta__.data_type.__name__
        for discriminant, alternative in cls.__hla_alternatives__.items():
            alt = ET.SubElement(node, "alternative")
            ET.SubElement(alt, "enumerator").text = cls._alternative_enumerator(
                discriminant,
                alternative,
            )
            ET.SubElement(alt, "name").text = alternative.name
            ET.SubElement(alt, "dataType").text = alternative.data_type.__name__
            if alternative.semantics:
                ET.SubElement(alt, "semantics").text = alternative.semantics
        ET.SubElement(node, "encoding").text = cls.__hla_variant_meta__.encoding
        if cls.__hla_variant_meta__.semantics:
            ET.SubElement(node, "semantics").text = cls.__hla_variant_meta__.semantics
    
