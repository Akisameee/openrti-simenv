from dataclasses import dataclass
from typing import Optional, Annotated, Literal, Union, Type

from .types.base import HLADataType
from .base import HLAMetaField


HLADimensionNormalizationType = Literal["linear"]
HLADimensionValueType = Union[Literal["Excluded"], str]


@dataclass
class HLADimensionMetaField(HLAMetaField):
    name: str
    data_type: Type[HLADataType]
    upper_bound: Optional[int] = None
    normalization: HLADimensionNormalizationType = "linear"
    value: HLADimensionValueType = "Excluded"


HLAUpdateType = Literal["Static", "Periodic", "Conditional", "NA"]
HLAOwnershipType = Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"]
HLASharingType = Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"]
HLADimensionsType = Union[Literal["NA"], HLADimensionMetaField]
HLATransportationType = Literal["HLAreliable", "HLAbestEffort"]
HLAOrderType = Literal["Receive", "TimeStamp"]


@dataclass
class HLAObjectClassMetaField(HLAMetaField):
    semantics: Optional[str] = None


@dataclass
class HLAAttributeMetaField(HLAMetaField):
    data_type: Type[HLADataType]
    update_type: HLAUpdateType = "Static"
    ownership: HLAOwnershipType = "DivestAcquire"
    sharing: HLASharingType = "PublishSubscribe"
    dimensions: HLADimensionsType = "NA"
    transportation: HLATransportationType = "HLAreliable"
    order: HLAOrderType = "TimeStamp"
    semantics: Optional[str] = None


@dataclass
class HLAInteractionClassMetaField(HLAMetaField):
    sharing: HLASharingType = "PublishSubscribe"
    transportation: HLATransportationType = "HLAreliable"
    order: HLAOrderType = "TimeStamp"
    semantics: Optional[str] = None


@dataclass
class HLAParameterMetaField(HLAMetaField):
    data_type: Type[HLADataType]
    semantics: Optional[str] = None


HLARecordEncodingType = Literal["HLAfixedRecord"]
HLAvariableArrayEncodingType = Literal["HLAvariableArray"]


@dataclass
class HLARecordMetaField(HLAMetaField):
    encoding: HLARecordEncodingType = "HLAfixedRecord"
    semantics: Optional[str] = None


@dataclass
class HLARecordFieldMetaField(HLAMetaField):
    data_type: Type[HLADataType]
    semantics: Optional[str] = None

HLAVariableArrayCardinalityType = Literal["Dynamic"]


@dataclass
class HLAVariableArrayMetaField(HLAMetaField):
    data_type: Type[HLADataType]
    cardinality: HLAVariableArrayCardinalityType = "Dynamic"
    encoding: HLAvariableArrayEncodingType = "HLAvariableArray"
    semantics: Optional[str] = None

