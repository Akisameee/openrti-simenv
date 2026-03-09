import logging
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, computed_field, PrivateAttr
from typing import TYPE_CHECKING, List, Tuple, Dict, Optional, Annotated
from collections import defaultdict
if TYPE_CHECKING:
    from ..units.base_unit import UnitData
    from ..links.link import Link

from hla import (
    HLAFixedRecord,
    HLAIntEnumDataType,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAvariableArray,
    HLARecordMetaField,
    HLARecordFieldMetaField
)
from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin, PydanticListMixin
from .frequency import FrequencyBand, FrequencyHopTable
from .core import get_antenna_gain


class AntennaType(NamedEnumMixin, HLAIntEnumDataType):
    BASE = 0
    TRANSMITTER = 1
    RECEIVER = 2
    RADAR = 3
    JAMMER = 4

def random_attitude() -> Attitude:
    return Attitude(
        roll=np.random.uniform(-np.pi, np.pi),
        pitch=np.random.uniform(-np.pi, np.pi),
        yaw=np.random.uniform(-np.pi, np.pi)
    )

class Antenna(HLAFixedRecord, meta_field=HLARecordMetaField()):
    type: Annotated[AntennaType, HLARecordFieldMetaField(AntennaType, semantics="天线类型")]
    attitude: Annotated[Attitude, HLARecordFieldMetaField(Attitude, semantics="天线姿态")] = Field(default_factory=random_attitude)
    transmit_power: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="功率 (dBm)")] = Field(15.0, exclude=True)
    max_gain: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="最大增益 (dBi)")] = Field(5.0, exclude=True)
    min_gain: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="最小增益 (dBi)")] = Field(-13.5, exclude=True)
    azimuth_width: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="方位角主瓣宽度 (弧度制)")] = Field(1.5, exclude=True)
    elevation_width: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="俯仰角主瓣宽度 (弧度制)")] = Field(1.0, exclude=True)
    azimuth_decay: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="方位角旁瓣衰减因子")] = Field(0.5, exclude=True)
    elevation_decay: Annotated[float, HLARecordFieldMetaField(HLAfloat64BE, semantics="俯仰角旁瓣衰减因子")] = Field(0.5, exclude=True)

    _freq_scource: Optional[FrequencyHopTable] = PrivateAttr(None)
    ptr: Annotated[float, HLARecordFieldMetaField(HLAinteger32BE)] = Field(0, exclude=True)
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)
    
    @computed_field
    @property
    def freq(self) -> Optional[float]:
        return self._freq_scource.get_freq(self.ptr) if self._freq_scource else None

    def get_gain(self, azimuth: float, elevation: float) -> float:
        if self.azimuth_decay == 0.0 and self.elevation_decay == 0.0:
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
    
class AntennaManager(list[Antenna], PydanticListMixin):

    def __init__(self, antennas: List[Antenna]) -> None:
        super().__init__(antennas)
        # self.freq_hop_tables: Dict[FrequencyBand, FrequencyHopTable] = unit.freq_hop_tables
        # self.antennas: List[Antenna] = unit.antennas
        self.link_antennas: Dict[int, List[Antenna]] = {}

        self._available_tx_rx = None
        self.refresh_cache()

    def _filter_antennas(self, antenna_type: AntennaType) -> List[Antenna]:
        return [antenna for antenna in self if antenna.type == antenna_type]
    
    @staticmethod
    def _build_freq_index(antennas: List[Antenna]) -> Dict[float, List[Antenna]]:
        freq_index: Dict[float, List[Antenna]] = defaultdict(list)
        for antenna in antennas:
            freq = antenna.freq
            if freq is not None:
                freq_index[freq].append(antenna)
        return freq_index
    
    def refresh_cache(self):
        self._transmitters = self._filter_antennas(AntennaType.TRANSMITTER)
        self._jammers = self._filter_antennas(AntennaType.JAMMER)
        self._radars = self._filter_antennas(AntennaType.RADAR)
        self._receivers = self._filter_antennas(AntennaType.RECEIVER)
        self._all_tx_like = self._transmitters + self._jammers + self._radars
        self._all_rx_like = self._receivers + self._radars
        self._tx_freq_index = self._build_freq_index(self._all_tx_like)
        self._rx_freq_index = self._build_freq_index(self._all_rx_like)
        self._available_tx_rx = list(zip(
            [tx for tx in self._transmitters if tx.freq is None],
            [rx for rx in self._receivers if rx.freq is None]
        ))
    
    def append_antenna(self, antenna: Antenna) -> None:
        self.append(antenna)
        self.refresh_cache()

    def remove_antenna(self, antenna: Antenna) -> None:
        self.remove(antenna)
        self.refresh_cache()
    
    def get_tx_gain(self, from_pos: Position, to_pos: Position, freq: float) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        tx_antennas = self._tx_freq_index.get(freq, [])
        if not tx_antennas:
            return -60.0
        return max(
            antenna.get_gain(azimuth, elevation) 
            for antenna in tx_antennas
        )
    
    def get_tx_power(self, from_pos: Position, to_pos: Position, freq: float) -> float:
        """获取发射功率 (dBm)"""
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        tx_antennas = self._tx_freq_index.get(freq, [])
        if not tx_antennas:
            return -60.0
        return max(
            antenna.get_gain(azimuth, elevation) + antenna.transmit_power
            for antenna in tx_antennas
        )
    
    def get_rx_gain(self, from_pos: Position, to_pos: Position, freq: float) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        azimuth, elevation = to_pos.azim_elev_to(from_pos)
        rx_antennas = self._rx_freq_index.get(freq, [])
        if not rx_antennas:
            return -60.0
        return max(
            antenna.get_gain(azimuth, elevation) 
            for antenna in rx_antennas
        )
    
    def alloc_antenna(self, link: 'Link') -> None:
        """为链路分配天线"""
        other_unit = link.from_unit if link.to_unit == self.unit else link.to_unit
        azim_elev = self.unit.pose.azim_elev_to(other_unit.pose)
        for tx, rx in self._available_tx_rx:
            tx._freq_scource = self.freq_hop_tables[link.freq_band]
            rx._freq_scource = self.freq_hop_tables[link.freq_band]
            tx.set_azim_elev(azim_elev)
            rx.set_azim_elev(azim_elev)
            self.link_antennas[link.lid] = [tx, rx]
            return
        self.link_antennas[link.lid] = []
        logging.warning(f"{self.unit.name} 没有额外天线用于建立链路 {link.name}")
    
    def unalloc_antenna(self, link: 'Link') -> None:
        """为链路取消分配天线"""
        for antenna in self.link_antennas[link.lid]:
            antenna._freq_scource = None
        del self.link_antennas[link.lid]

    def update_antenna(self, link: 'Link') -> None:
        """更新天线的方位角和俯仰角"""
        other_unit = link.from_unit if link.to_unit == self.unit else link.to_unit
        azim_elev = self.unit.pose.azim_elev_to(other_unit.pose)
        for antenna in self.link_antennas[link.lid]:
            antenna.set_azim_elev(azim_elev)

    