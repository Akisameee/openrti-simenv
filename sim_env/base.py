from enum import Enum, IntEnum, StrEnum
from functools import cached_property
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field, model_validator, PrivateAttr
from typing import Union, Tuple, overload, List, Optional, Generator, Dict


from .mobility import *
from .utils import NamedEnumMixin
from hla import HLAIntEnumDataType

        
class Team(NamedEnumMixin, HLAIntEnumDataType):
    RED = 0
    BLUE = 1


class Resources(BaseModel):
    recon: float = 0
    strike: float = 0
    jam: float = 0
    comm: float = 0
    _allocated: List["Resources"] = PrivateAttr(default_factory=list)

    def __getitem__(self, key: Union[str, int]) -> float:
        if isinstance(key, str):
            return getattr(self, key)
        elif isinstance(key, int):
            if key == 0:
                return self.recon
            elif key == 1:
                return self.strike
            elif key == 2:
                return self.jam
            elif key == 3:
                return self.comm
            else:
                raise IndexError("key must be 0, 1, 2 or 3")
        else:
            raise TypeError("key must be str or int")
        
    def allocate(self, other: 'Resources') -> None:
        self._allocated.append(other)
        self.recon = self.recon - other.recon
        self.strike = self.strike - other.strike
        self.jam = self.jam - other.jam
        self.comm = self.comm - other.comm

    def unallocate(self, other: 'Resources') -> None:
        if other not in self._allocated:
            raise ValueError(f"{other} 未分配, 无法取消分配")
        self.recon = self.recon + other.recon
        self.strike = self.strike + other.strike
        self.jam = self.jam + other.jam
        self.comm = self.comm + other.comm
        self._allocated.remove(other)
    
    def check_zero(self) -> bool:
        return all(res <= 0 for res in self.to_array())
        
    def to_array(self, return_np: bool = False) -> Union[list[float], NDArray]:
        res_list = [self.recon, self.strike, self.jam, self.comm] 
        if return_np:
            return np.maximum(np.array(res_list), 0)
        else:
            return list(max(res, 0) for res in res_list)
        
    def check_enough(self, other: 'Resources') -> bool:
        return self.to_array() >= other.to_array()
    
    def check_useful(self, other: 'Resources') -> bool:
        return any(self[i] > 0 and other[i] > 0 for i in range(4))
    
    def __hash__(self):
        return hash(tuple(self.to_array()))
    
    def __eq__(self, other: 'Resources'):
        return self.to_array() == other.to_array()


class TaskType(NamedEnumMixin, HLAIntEnumDataType):
    MOVE = 0
    RECON = 1
    STRIKE = 2
    JAM = 3


class Task(BaseModel):
    type: TaskType
    tid: int
    target_uid: int = Field(default=None)
    exec_uids: List[int] = Field(default_factory=list)
    position: Position
    resources: Resources
    modified_resources: Resources = Field(default=None, exclude=True)
    priority: int = Field(default=1)
    _uid_resources: Dict[int, Resources] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def add_original_resources(self) -> "Task":
        if self.modified_resources is None:
            self.modified_resources = self.resources.model_copy()
        return self
    
    def alloc_unit(self, uid: int, resources: Resources) -> None:
        if uid in self.exec_uids:
            raise ValueError(f"单位 {uid} 已分配至任务 {self.tid} 中")
        self.exec_uids.append(uid)
        self._uid_resources[uid] = resources
        self.modified_resources.allocate(resources)
    
    def unalloc_unit(self, uid: int) -> None: 
        if uid not in self.exec_uids:
            raise ValueError(f"单位 {uid} 未分配至任务 {self.tid} 中")
        try:
            self.exec_uids.remove(uid)
            resources = self._uid_resources.pop(uid)
            self.modified_resources.unallocate(resources)
        except: pass


class ProtocolType(NamedEnumMixin, HLAIntEnumDataType):
    BASE = 0
    UNKNOWN = 1
    LINK11 = 2
    LINK16 = 3
    CONVERTER = 4

    def support(self, other: 'ProtocolType') -> bool:
        if self == other:
            return True
        if self == ProtocolType.CONVERTER or other == ProtocolType.CONVERTER:
            return True
        return False


class CastType(NamedEnumMixin, HLAIntEnumDataType):
    UNICAST = 0
    BROADCAST = 1
    MULTICAST = 2


class ModulationType(NamedEnumMixin, HLAIntEnumDataType):
    BPSK = 2
    QPSK = 4
    PSK8 = 8
    QAM16 = 16
    QAM64 = 64
    QAM256 = 256
    QAM1024 = 1024
    QAM4096 = 4096

    @cached_property
    def spectral_efficiency(self) -> float:
        return float(self.value.bit_length() - 1)


class TaskAssignmentType(NamedEnumMixin, IntEnum):
    """任务分配类型枚举"""
    NONE = 0
    RANDOM = 1
    COALITION = 2
    HEURISTIC = 3


class TaskReconstructionType(NamedEnumMixin, IntEnum):
    """任务重建类型枚举"""
    NONE = 0
    RANDOM = 1
    QUICK_ADJUSTMENT = 2
    PRIORITY_BASED = 3


class TopologyConstructionType(NamedEnumMixin, IntEnum):
    """拓扑构造类型枚举"""
    NONE = 0
    MINIMUM_SPANNING_TREE = 1
    RESILIENT_GRAPH = 2
