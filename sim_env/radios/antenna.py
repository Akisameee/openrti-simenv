import logging
import construct as cs
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, computed_field, PrivateAttr
from typing import TYPE_CHECKING, List, Tuple, Dict, Optional, Annotated
from collections import defaultdict
if TYPE_CHECKING:
    from ..units.base_unit import UnitData
    from ..links.link import LinkData

from hla import (
    HLAFixedRecord,
    HLAIntEnumDataType,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAvariableArray,
    HLARecordAnnotation,
    HLARecordFieldAnnotation
)
from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin, PydanticListMixin
from .frequency import FrequencyBand, FrequencyHopTable
from .core import get_antenna_gain


class AntennaType(NamedEnumMixin, HLAIntEnumDataType):
    BASE = 0
    TRANSCEIVER = 1 # 收发传输天线
    OMNI = 2 # 全向天线
    RADAR = 3 # 雷达
    JAMMER = 4 # 干扰天线

def random_attitude() -> Attitude:
    return Attitude(
        roll=np.random.uniform(-np.pi, np.pi),
        pitch=np.random.uniform(-np.pi, np.pi),
        yaw=np.random.uniform(-np.pi, np.pi)
    )

class Antenna(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    type: Annotated[AntennaType, HLARecordFieldAnnotation(AntennaType, semantics="天线类型")]
    attitude: Annotated[Attitude, HLARecordFieldAnnotation(Attitude, semantics="天线姿态")] = Field(default_factory=random_attitude)
    transmit_power: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="功率 (dBm)")] = Field(15.0)
    max_gain: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="最大增益 (dBi)")] = Field(5.0)
    min_gain: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="最小增益 (dBi)")] = Field(-13.5)
    azimuth_width: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="方位角主瓣宽度 (弧度制)")] = Field(1.5)
    elevation_width: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="俯仰角主瓣宽度 (弧度制)")] = Field(1.0)
    azimuth_decay: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="方位角旁瓣衰减因子")] = Field(0.5)
    elevation_decay: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="俯仰角旁瓣衰减因子")] = Field(0.5)

    freq: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE, semantics="工作频率")] = Field(0)
    target_uid: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE, semantics="当前指向的目标节点ID")] = Field(-1)
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

    @property
    def working(self) -> bool:
        return self.freq != 0

    def get_gain(self, azimuth: float, elevation: float) -> float:
        if self.type == AntennaType.OMNI:
            return self.max_gain
        return get_antenna_gain(
            max_gain=self.max_gain,
            min_gain=self.min_gain,
            azimuth_width=self.azimuth_width,
            elevation_width=self.elevation_width,
            azimuth_decay=self.azimuth_decay,
            elevation_decay=self.elevation_decay,
            azimuth=round(azimuth - self.attitude.azimuth, 2),
            elevation=round(elevation - self.attitude.elevation, 2)
        )
    
    def set_azim_elev(self, azim_elev: Tuple[float, float], rand: float = None) -> None:
        """设置天线方位角和俯仰角"""
        self.attitude.azim_elev = (
            azim_elev[0] + np.random.uniform(-rand, rand) if rand else azim_elev[0],
            azim_elev[1] + np.random.uniform(-rand, rand) if rand else azim_elev[1]
        )

    def get_tx_gain(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        if self.freq != freq:
            return -60.0
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        return self.get_gain(azimuth, elevation)
    
    def get_tx_power(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """获取发射功率 (dBm)"""
        return self.transmit_power + self.get_tx_gain(from_pos, to_pos, freq)
    
    def get_rx_gain(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        if self.freq != freq:
            return -60.0
        azimuth, elevation = to_pos.azim_elev_to(from_pos)
        return self.get_gain(azimuth, elevation)
    
class AntennaManager(list[Antenna], PydanticListMixin):
    _construct: cs.Construct

    def __init__(self, antennas: List[Antenna]) -> None:
        super().__init__(antennas)
        self._update_target: List[Tuple[Antenna, Antenna]] = []
        self.refresh_cache()

    @classmethod
    def decode(cls, b: bytes, target: Optional[List[Antenna]] = None) -> List[Antenna]:
        if target is None:
            return cls(cls._construct.parse(b))

        prev_states = [antenna.model_copy() for antenna in target]
        antennas: List[Antenna] = cls._construct.parse(b, target=target)

        if isinstance(target, cls):
            target._update_target.clear()
            for prev_antenna, antenna in zip(prev_states, antennas):
                if prev_antenna.target_uid != antenna.target_uid or \
                    prev_antenna.freq != antenna.freq:
                    target._update_target.append((prev_antenna, antenna.model_copy()))

        target[:] = antennas
        if isinstance(target, cls):
            target.refresh_cache()
        return target

    def _filter_antennas(self, antenna_type: AntennaType) -> List[Antenna]:
        return [antenna for antenna in self if antenna.type == antenna_type]
    
    @staticmethod
    def _build_freq_index(antennas: List[Antenna]) -> Dict[int, List[Antenna]]:
        freq_index: Dict[int, List[Antenna]] = defaultdict(list)
        for antenna in antennas:
            freq = antenna.freq
            if freq is not None:
                freq_index[freq].append(antenna)
        return freq_index
    
    def refresh_cache(self):
        self._transceivers = self._filter_antennas(AntennaType.TRANSCEIVER)
        self._omnis = self._filter_antennas(AntennaType.OMNI)
        self._jammers = self._filter_antennas(AntennaType.JAMMER)
        self._radars = self._filter_antennas(AntennaType.RADAR)
        self._all_tx_like = self._transceivers + self._omnis + self._jammers + self._radars
        self._all_rx_like = self._transceivers + self._omnis + self._radars
        self._tx_freq_index = self._build_freq_index(self._all_tx_like)
        self._rx_freq_index = self._build_freq_index(self._all_rx_like)
    
    def append_antenna(self, antenna: Antenna) -> None:
        self.append(antenna)
        self.refresh_cache()

    def remove_antenna(self, antenna: Antenna) -> None:
        self.remove(antenna)
        self.refresh_cache()
    
    def get_tx_gain(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        tx_antennas = self._tx_freq_index.get(freq, [])
        if not tx_antennas:
            return -60.0
        return max(
            antenna.get_gain(azimuth, elevation) 
            for antenna in tx_antennas
        )
    
    def get_tx_power(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """获取发射功率 (dBm)"""
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        tx_antennas = self._tx_freq_index.get(freq, [])
        if not tx_antennas:
            return -60.0
        return max(
            antenna.get_gain(azimuth, elevation) + antenna.transmit_power
            for antenna in tx_antennas
        )
    
    def get_rx_gain(self, from_pos: Position, to_pos: Position, freq: int) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        rx_antennas = self._rx_freq_index.get(freq, [])
        if not rx_antennas:
            return -60.0
        azimuth, elevation = to_pos.azim_elev_to(from_pos)
        return max(
            antenna.get_gain(azimuth, elevation) 
            for antenna in rx_antennas
        )

    def set_channel(self, idx: int, freq: int, target_uid: int) -> None:
        """为目标分配信道"""
        if idx >= len(self): raise IndexError(f"天线索引 {idx} 超出范围")
        self[idx].freq = freq
        self[idx].target_uid = target_uid
        self._tx_freq_index[freq].append(self[idx])
        self._rx_freq_index[freq].append(self[idx])
    
    def unset_channel(self, idx: int) -> None:
        """取消天线信道"""
        if 0 <= idx < len(self):
            self._tx_freq_index[self[idx].freq].remove(self[idx])
            self._rx_freq_index[self[idx].freq].remove(self[idx])
            self[idx].freq = 0
            self[idx].target_uid = -1
        else:
            raise IndexError(f"天线索引 {idx} 超出范围")

    
