from pydantic import BaseModel, Field, model_serializer, PrivateAttr
# from pydantic.dataclasses import dataclass
# from dataclasses import dataclass, field
import numpy as np
import math
from typing import Tuple, Dict, ClassVar, Literal, List, Optional, Annotated
from scipy.spatial.transform import Rotation
from pyproj import Transformer

from hla import (
    HLAFixedRecord,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAfloat64BE
)

class Position(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    """坐标"""
    lon: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    lat: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    alt: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    _enu_cached: Optional[Tuple[float, float, float]] = PrivateAttr(default=None)
    
    _lla_to_utm: ClassVar[Transformer] = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)
    _utm_to_lla: ClassVar[Transformer] = Transformer.from_crs("EPSG:32650", "EPSG:4326", always_xy=True)

    def __eq__(self, other: "Position") -> bool:
        if hasattr(other, "lla"):
            return self.lla == other.lla
        else: return False

    def set_attr_fast(self, key: str, value) -> None:
        super().set_attr_fast(key, value)
        if key in {"lon", "lat", "alt"}:
            self._enu_cached = None
    
    @property
    def lla(self) -> Tuple[float, float, float]:
        return (self.lon, self.lat, self.alt)

    @lla.setter
    def lla(self, value: Tuple[float, float, float]):
        self.lon, self.lat, self.alt = value
        self._enu_cached = None
    
    @property
    def enu(self) -> Tuple[float, float, float]:
        if self._enu_cached is not None:
            return self._enu_cached
        enu = self._lla_to_utm.transform(self.lon, self.lat, self.alt)
        self._enu_cached = enu
        return enu
    
    @enu.setter
    def enu(self, value: Tuple[float, float, float]):
        (
            self.__dict__["lon"],
            self.__dict__["lat"],
            self.__dict__["alt"]
        ) = self._utm_to_lla.transform(*value)
        self._enu_cached = value
    
    @classmethod
    def from_lla(
        cls,
        lon: float, lat: float, alt: float,
        **kwargs
    ) -> "Position":
        return cls(lon=lon, lat=lat, alt=alt, **kwargs)
    
    @classmethod
    def from_enu(
        cls,
        east: float, north: float, up: float,
        **kwargs
    ) -> "Position":
        lon, lat, alt = cls._utm_to_lla.transform(east, north, up)
        instance = cls(lon=lon, lat=lat, alt=alt, **kwargs)
        instance._enu_cached = (east, north, up)
        return instance
    
    def lla_to_enu(self, lon: float, lat: float, alt: float) -> Tuple[float, float, float]:
        return self._lla_to_utm.transform(lon, lat, alt)
    
    def enu_to_lla(self, east: float, north: float, up: float) -> Tuple[float, float, float]:
        return self._utm_to_lla.transform(east, north, up)

    def enu_offset(self, other: "Position") -> Tuple[float, float, float]:
        e1, n1, u1 = self.enu
        e2, n2, u2 = other.enu
        return e2 - e1, n2 - n1, u2 - u1
    
    def distance(self, other: "Position") -> float:
        return math.hypot(*self.enu_offset(other))
    
    def azimuth_to(self, other: "Position") -> float:
        east_offset, north_offset, _ = self.enu_offset(other)
        return math.atan2(north_offset, east_offset)
    
    def elevation_to(self, other: "Position") -> float:
        east_offset, north_offset, up = self.enu_offset(other)
        horizontal_distance = math.hypot(east_offset, north_offset)
        if math.isclose(horizontal_distance, 0.0, abs_tol=1e-6):
            return np.pi / 2 if up > 0 else -np.pi / 2
        return math.atan2(up, horizontal_distance)
    
    def azim_elev_to(self, other: "Position") -> Tuple[float, float]:
        east_offset, north_offset, up = self.enu_offset(other)
        azimuth = math.atan2(north_offset, east_offset)
        horizontal_distance = math.hypot(east_offset, north_offset)
        if math.isclose(horizontal_distance, 0.0, abs_tol=1e-6):
            elevation = np.pi / 2 if up > 0 else -np.pi / 2
        else: elevation = math.atan2(up, horizontal_distance)
        return azimuth, elevation

    @model_serializer
    def serialize_position(self) -> Dict[str, float]:
        return {
            "lon": float(self.lon),
            "lat": float(self.lat),
            "alt": float(self.alt)
        }

class Attitude(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    """姿态"""
    roll: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    pitch: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    yaw: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE)]
    # rpy旋转顺序, 大写表示内旋, 小写表示外旋
    rot_seq: Literal["ZYX", "XYZ", "zyx", "xyz"] = Field(default="ZYX", exclude=True)
    _init_heading: ClassVar[List[float]] = [1.0, 0.0, 0.0]

    def __eq__(self, other: "Attitude") -> bool:
        if hasattr(other, "rpy"):
            return self.rpy == other.rpy
        else: return False

    @property
    def rpy(self) -> Tuple[float, float, float]:
        return (self.roll, self.pitch, self.yaw)
    
    @rpy.setter
    def rpy(self, value: Tuple[float, float, float]):
        self.roll, self.pitch, self.yaw = value

    @property
    def _rotation(self) -> Rotation:
        return Rotation.from_euler(self.rot_seq, [self.roll, self.pitch, self.yaw], degrees=False)
    
    @classmethod
    def from_rpy(
        cls,
        roll: float, pitch: float, yaw: float,
        **kwargs
    ) -> "Attitude":
        return cls(roll=roll, pitch=pitch, yaw=yaw, **kwargs)

    @property
    def azimuth(self) -> float:
        if self.rot_seq == "ZYX" or self.rot_seq == "xyz":
            return self.yaw
        v = self._rotation.apply(self._init_heading)
        return np.arctan2(v[1], v[0])
    
    @azimuth.setter
    def azimuth(self, value: float):
        self.azim_elev = (value, self.elevation)

    @property
    def elevation(self) -> float:
        if self.rot_seq == "ZYX" or self.rot_seq == "xyz":
            return self.pitch
        v = self._rotation.apply(self._init_heading)
        z_clamped = np.clip(v[2], -1.0, 1.0)
        return np.arcsin(z_clamped)
    
    @elevation.setter
    def elevation(self, value: float):
        self.azim_elev = (self.azimuth, value)

    @property
    def azim_elev(self) -> Tuple[float, float]:
        return (self.azimuth, self.elevation)

    @azim_elev.setter
    def azim_elev(self, value: Tuple[float, float]):
        if self.rot_seq == "ZYX" or self.rot_seq == "xyz":
            self.yaw, self.pitch = value
            return
        
        target_az, target_el = value
        # 1. 计算目标向量 (Target Vector)
        target_vec = np.array([
            np.cos(target_el) * np.cos(target_az),
            np.cos(target_el) * np.sin(target_az),
            np.sin(target_el)
        ])
        # 2. 获取当前向量 (Current Vector / Body X)
        r_current = self._rotation
        current_vec = r_current.apply(self._init_heading)
        # 3. 计算对齐旋转 (最短路径)
        cross_prod = np.cross(current_vec, target_vec)
        dot_prod = np.dot(current_vec, target_vec)
        norm_cross = np.linalg.norm(cross_prod)
        if norm_cross < 1e-8: # 向量平行或反向
            if dot_prod > 0: # 方向相同，无需旋转
                return
            else: # 方向相反 (180度翻转)
                r_delta = Rotation.from_euler("z", np.pi)
        else:
            # 计算旋转轴和角度
            angle = np.arctan2(norm_cross, dot_prod)
            rot_vec = (cross_prod / norm_cross) * angle
            r_delta = Rotation.from_rotvec(rot_vec)
        # 4. 应用旋转: New = Delta * Current
        r_new = r_delta * r_current
        # 5. 更新欧拉角
        self.rpy = r_new.as_euler(self.rot_seq)

    @model_serializer
    def serialize_attitude(self) -> Dict[str, float]:
        return {
            "roll": float(self.roll),
            "pitch": float(self.pitch),
            "yaw": float(self.yaw)
        }


class Pose(Attitude, Position, meta_field=HLARecordAnnotation()):
    """位置姿态"""
    def __eq__(self, other: "Pose"):
        if hasattr(other, "lla"): same_lla = self.lla == other.lla
        else: same_lla = False
        if hasattr(other, "rpy"): same_rpy = self.rpy == other.rpy
        else: same_rpy = False
        return same_lla and same_rpy
    
    @classmethod
    def from_pos(
        cls,
        position: Position,
        roll: float = 0.0, pitch: float = 0.0, yaw: float = 0.0
    ) -> "Pose":
        return cls(
            lon=position.lon, lat=position.lat, alt=position.alt,
            roll=roll, pitch=pitch, yaw=yaw
        )
    
    @model_serializer
    def serialize_pose(self) -> Dict[str, float]:
        return {
            **self.serialize_position(),
            **self.serialize_attitude()
        }
    
