from dataclasses import dataclass
from typing import Optional, Annotated, Literal

@dataclass
class FOMAttribute:
    update_type: Literal["Static", "Periodic", "Conditional"] = "Static"
    ownership: Literal["Divest", "Acquire", "DivestAcquire", "NoTransfer"] = "Divest"
    sharing: Literal["Publish", "Subscribe", "PublishSubscribe", "Neither"] = "PublishSubscribe"
    transportation: str = "HLAreliable"
    order: str = "TimeStamp"

@dataclass
class FOMParameter:
    pass

@dataclass
class FOMRecordData:
    pass
