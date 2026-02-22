from dataclasses import dataclass
from typing import Optional, Annotated, Literal, Union

from .type import HLADataType
from .base import HLAMetaField


HLADimensionNormalizationType = Literal["linear"]
HLADimensionValueType = Union[Literal["Excluded"], str]

class HLADimensionMetaField(HLAMetaField):
    name: str
    data_type: HLADataType
    upper_bound: Optional[int] = None
    normalization: HLADimensionNormalizationType = "linear"
    value: HLADimensionValueType = "Excluded"


HLAUpdateType = Literal["Static", "Periodic", "Conditional", "NA"]
HLAOwnershipType = Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"]
HLASharingType = Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"]
HLADimensionsType = Union[Literal["NA"], HLADimensionMetaField]
HLATransportationType = Literal["HLAreliable"]
HLAOrderType = Literal["Receive", "TimeStamp"]


class HLAObjectClassMetaField(HLAMetaField):
    pass


class HLAInteractionClassMetaField(HLAMetaField):
    pass


class HLAAttributeMetaField(HLAMetaField):
    data_type: HLADataType
    update_type: HLAUpdateType = "Static"
    ownership: HLAOwnershipType = "NoTransfer"
    sharing: HLASharingType = "PublishSubscribe"
    dimensions: HLADimensionsType = "NA"
    transportation: HLATransportationType = "HLAreliable"
    order: HLAOrderType = "TimeStamp"
    sementics: Optional[str] = None
    

class HLAParameterMetaField(HLAMetaField):
    data_type: HLADataType


class HLARecordDataMetaField(HLAMetaField):
    data_type: HLADataType
