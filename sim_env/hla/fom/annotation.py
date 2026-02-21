from dataclasses import dataclass
from typing import Optional, Annotated, Literal, Union

from ..type import HLADataType


FOMDimensionNormalizationType = Literal["linear"]
FOMDimensionValueType = Union[Literal["Excluded"], str]

@dataclass
class FOMDimension:
    name: str
    data_type: HLADataType
    upper_bound: Optional[int] = None
    normalization: FOMDimensionNormalizationType = "linear"
    value: FOMDimensionValueType = "Excluded"


FOMUpdateType = Literal["Static", "Periodic", "Conditional", "NA"]
FOMOwnershipType = Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"]
FOMSharingType = Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"]
FOMDimensionsType = Union[Literal["NA"], FOMDimension]
FOMTransportationType = Literal["HLAreliable"]
FOMOrderType = Literal["Receive", "TimeStamp"]

@dataclass
class FOMObjectClass:
    pass

@dataclass
class FOMInteractionClass:
    pass

@dataclass
class FOMAttribute:
    data_type: HLADataType
    update_type: FOMUpdateType = "Static"
    ownership: FOMOwnershipType = "NoTransfer"
    sharing: FOMSharingType = "PublishSubscribe"
    dimensions: FOMDimensionsType = "NA"
    transportation: FOMTransportationType = "HLAreliable"
    order: FOMOrderType = "TimeStamp"
    sementics: Optional[str] = None
    

@dataclass
class FOMParameter:
    data_type: HLADataType

@dataclass
class FOMRecordData:
    data_type: HLADataType
