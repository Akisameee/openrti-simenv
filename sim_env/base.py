import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field, model_validator, PrivateAttr
from typing import Union, Tuple, overload, List, Optional, Generator, Dict

from .mobility import *
from .utils import *

class LLBBox(BaseModel):
    lon_min: float
    lon_max: float
    lat_min: float
    lat_max: float

    @property
    def lon_range(self) -> Tuple[float, float]:
        return (self.lon_min, self.lon_max)
    
    @property
    def lat_range(self) -> Tuple[float, float]:
        return (self.lat_min, self.lat_max)
    
    @property
    def lon_dist(self) -> float:
        return self.lon_max - self.lon_min
    
    @property
    def lat_dist(self) -> float:
        return self.lat_max - self.lat_min
    
    @property
    def center(self) -> Tuple[float, float]:
        return (self.lon_min + self.lon_max) / 2.0, (self.lat_min + self.lat_max) / 2.0

    @overload
    def contains(self, position: Position) -> bool: ...
    @overload
    def contains(self, area: 'LLBBox') -> bool: ...
    def contains(self, arg: Union[Position, 'LLBBox']) -> bool:
        if isinstance(arg, Position):
            return self.lon_min <= arg.lon <= self.lon_max and \
                self.lat_min <= arg.lat <= self.lat_max
        elif isinstance(arg, LLBBox):
            return self.lon_min <= arg.lon_min and self.lon_max >= arg.lon_max and \
                self.lat_min <= arg.lat_min and self.lat_max >= arg.lat_max
        
    def __hash__(self):
        return hash((self.lon_min, self.lon_max, self.lat_min, self.lat_max))
        
class Team(NamedEnum):
    RED = "red"
    BLUE = "blue"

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

class TaskType(NamedEnum):
    MOVE = 0
    RECON = 1
    STRIKE = 2
    JAM = 3

class Task:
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

class ProtocolType(NamedEnum):
    BASE = "base"
    UNKNOWN = "unknown"
    LINK11 = "link11"
    LINK16 = "link16"
    CONVERTER = "converter"

    def support(self, other: 'ProtocolType') -> bool:
        if self == other:
            return True
        if self == ProtocolType.CONVERTER or other == ProtocolType.CONVERTER:
            return True
        return False


class TaskAssignmentType(NamedEnum):
    """任务分配类型枚举"""
    NONE = "none"
    RANDOM = "random"
    COALITION = "coalition"
    HEURISTIC = "heuristic"

class TaskReconstructionType(NamedEnum):
    """任务重建类型枚举"""
    NONE = "none"
    RANDOM = "random"
    QUICK_ADJUSTMENT = "quick_adjustment"
    PRIORITY_BASED = "priority_based"

class TopologyConstructionType(NamedEnum):
    """拓扑构造类型枚举"""
    NONE = "none"
    MINIMUM_SPANNING_TREE = "minimum_spanning_tree"
    RESILIENT_GRAPH = "resilient_graph"
