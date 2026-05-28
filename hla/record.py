from rti1516e import (
    RTIambassador,
    ObjectClassHandle,
    AttributeHandle,
)
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Any, ClassVar, Type

from pydantic import model_validator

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
    __hla_alternatives__: ClassVar[Dict[Any, HLAVariantAlternativeAnnotation]] = {}
    _hla_codec: ClassVar[HLACodec]

    discriminant: Any
    value: Any

    @classmethod
    def _normalize_discriminant(cls, discriminant: Any) -> Any:
        data_type = cls.__hla_meta__.data_type
        if isinstance(discriminant, data_type):
            return discriminant
        if isinstance(discriminant, str):
            try:
                return data_type[discriminant]
            except KeyError:
                return discriminant
        try:
            return data_type(discriminant)
        except (TypeError, ValueError):
            return discriminant

    @classmethod
    def _get_alternative(cls, discriminant: Any) -> HLAVariantAlternativeAnnotation:
        alternative = cls.__hla_alternatives__.get(discriminant)
        if alternative is not None:
            return alternative
        if hasattr(discriminant, "__int__"):
            alternative = cls.__hla_alternatives__.get(int(discriminant))
            if alternative is not None:
                return alternative
        raise ValueError(f"unsupported variant discriminant: {discriminant!r}")

    @model_validator(mode="after")
    def normalize_value(self) -> "HLAVariantRecord":
        discriminant = self._normalize_discriminant(self.discriminant)
        alternative = self._get_alternative(discriminant)
        value_type = alternative.data_type
        value = self.value
        if not isinstance(value, value_type):
            if isinstance(value, dict) and hasattr(value_type, "model_validate"):
                value = value_type.model_validate(value)
            else:
                value = value_type(value)
        self.set_attr_fast("discriminant", discriminant)
        self.set_attr_fast("value", value)
        return self

    @classmethod
    def __pydantic_init_subclass__(cls: Type["HLAVariantRecord"], **kwargs: Any):
        super().__pydantic_init_subclass__(**kwargs)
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
        variant_meta = cls.__hla_meta__
        if variant_meta is None:
            raise ValueError(f"{cls.__name__} has no HLA variant record annotation")
        node = ET.SubElement(root, "variantRecord")
        ET.SubElement(node, "name").text = cls.__name__
        ET.SubElement(node, "discriminant").text = variant_meta.discriminant
        ET.SubElement(node, "dataType").text = variant_meta.data_type.__name__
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
        ET.SubElement(node, "encoding").text = variant_meta.encoding
        if variant_meta.semantics:
            ET.SubElement(node, "semantics").text = variant_meta.semantics
    
