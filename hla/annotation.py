from dataclasses import dataclass
from typing import Optional, Annotated, Literal, Union, Type, Any, Dict

from .types.common import HLADataType
from .common import HLAAnnotation, HLAClassRoot, HLAinteractionRoot, HLAobjectRoot


HLADimensionNormalizationType = Literal["linear"]
HLADimensionValueType = Union[Literal["Excluded"], str]


@dataclass
class HLADimensionAnnotation(HLAAnnotation):
    name: str
    data_type: Type[HLADataType]
    upper_bound: Optional[int] = None
    normalization: HLADimensionNormalizationType = "linear"
    value: HLADimensionValueType = "Excluded"


HLAUpdateType = Literal["Static", "Periodic", "Conditional", "NA"]
HLAOwnershipType = Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"]
HLASharingType = Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"]
HLADimensionsType = Union[Literal["NA"], HLADimensionAnnotation]
HLATransportationType = Literal["HLAreliable", "HLAbestEffort"]
HLAOrderType = Literal["Receive", "TimeStamp"]


@dataclass
class HLAObjectClassAnnotation(HLAAnnotation):
    parent: Type[HLAClassRoot] = HLAobjectRoot
    semantics: Optional[str] = None


@dataclass
class HLAAttributeAnnotation(HLAAnnotation):
    data_type: Type[HLADataType]
    update_type: HLAUpdateType = "Static"
    ownership: HLAOwnershipType = "DivestAcquire"
    sharing: HLASharingType = "PublishSubscribe"
    dimensions: HLADimensionsType = "NA"
    transportation: HLATransportationType = "HLAreliable"
    order: HLAOrderType = "TimeStamp"
    semantics: Optional[str] = None


@dataclass
class HLAInteractionClassAnnotation(HLAAnnotation):
    parent: Type[HLAClassRoot] = HLAinteractionRoot
    sharing: HLASharingType = "PublishSubscribe"
    transportation: HLATransportationType = "HLAreliable"
    order: HLAOrderType = "TimeStamp"
    semantics: Optional[str] = None


@dataclass
class HLAParameterAnnotation(HLAAnnotation):
    data_type: Type[HLADataType]
    semantics: Optional[str] = None


HLARecordEncodingType = Literal["HLAfixedRecord"]
HLAVariantRecordEncodingType = Literal["HLAvariantRecord"]
HLAvariableArrayEncodingType = Literal["HLAvariableArray"]


@dataclass
class HLARecordAnnotation(HLAAnnotation):
    encoding: HLARecordEncodingType = "HLAfixedRecord"
    semantics: Optional[str] = None


@dataclass
class HLARecordFieldAnnotation(HLAAnnotation):
    data_type: Type[HLADataType]
    semantics: Optional[str] = None


@dataclass
class HLAVariantAlternativeAnnotation(HLAAnnotation):
    name: str
    data_type: Type[HLADataType]
    enumerator: Optional[str] = None
    semantics: Optional[str] = None


@dataclass
class HLAVariantRecordAnnotation(HLAAnnotation):
    discriminant: str
    alternatives: Dict[Any, HLAVariantAlternativeAnnotation]
    encoding: HLAVariantRecordEncodingType = "HLAvariantRecord"
    semantics: Optional[str] = None

    @property
    def data_type(self) -> Type[HLADataType]:
        return type(next(iter(self.alternatives)))


HLAVariableArrayCardinalityType = Literal["Dynamic"]


@dataclass
class HLAVariableArrayAnnotation(HLAAnnotation):
    data_type: Type[HLADataType]
    cardinality: HLAVariableArrayCardinalityType = "Dynamic"
    encoding: HLAvariableArrayEncodingType = "HLAvariableArray"
    semantics: Optional[str] = None
