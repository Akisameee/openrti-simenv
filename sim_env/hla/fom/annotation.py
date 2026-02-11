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
    pass
