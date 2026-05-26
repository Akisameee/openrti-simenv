import numpy as np
from pydantic import ConfigDict, Field
from typing import List, Tuple, Annotated
from hla import (
    HLAFixedRecord,
    HLAIntEnumDataType,
    HLAinteger32BE,
    HLAfloat64BE,
    HLARecordAnnotation,
    HLARecordFieldAnnotation
)
from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin
from .base import FrequencyBand
from .core import get_antenna_gain


class AntennaType(NamedEnumMixin, HLAIntEnumDataType):
    BASE = 0
    TRANSCEIVER = 1 # 收发传输天线
    OMNI = 2 # 全向天线
    RADAR = 3 # 雷达
    JAMMER = 4 # 干扰天线


def ensure_antenna_indices(antennas: List["Antenna"]) -> None:
    for idx, antenna in enumerate(antennas):
        if antenna.idx < 0:
            antenna.idx = idx


def random_attitude() -> Attitude:
    return Attitude(
        roll=np.random.uniform(-np.pi, np.pi),
        pitch=np.random.uniform(-np.pi, np.pi),
        yaw=np.random.uniform(-np.pi, np.pi)
    )

class Antenna(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    idx: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE, semantics="节点内天线索引")] = Field(-1)
    type: Annotated[AntennaType, HLARecordFieldAnnotation(AntennaType, semantics="天线类型")]
    attitude: Annotated[Attitude, HLARecordFieldAnnotation(Attitude, semantics="天线姿态")] = Field(default_factory=random_attitude)
    transmit_power: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="功率 (dBm)")] = Field(15.0)
    max_gain: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="最大增益 (dBi)")] = Field(5.0)
    min_gain: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="最小增益 (dBi)")] = Field(-13.5)
    azimuth_width: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="方位角主瓣宽度 (弧度制)")] = Field(1.5)
    elevation_width: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="俯仰角主瓣宽度 (弧度制)")] = Field(1.0)
    azimuth_decay: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="方位角旁瓣衰减因子")] = Field(0.5)
    elevation_decay: Annotated[float, HLARecordFieldAnnotation(HLAfloat64BE, semantics="俯仰角旁瓣衰减因子")] = Field(0.5)

    freq_band: Annotated[FrequencyBand, HLARecordFieldAnnotation(FrequencyBand, semantics="工作频段")] = Field(default_factory=FrequencyBand.empty)
    target_uid: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE, semantics="当前指向的目标节点ID")] = Field(-1)
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

    @property
    def working(self) -> bool:
        return self.freq_band.freq_min != 0 or self.freq_band.freq_max != 0

    @property
    def freq(self) -> int:
        return int(self.freq_band.midpoint)

    @freq.setter
    def freq(self, value: int) -> None:
        if value == 0:
            self.freq_band = FrequencyBand.empty()
        else:
            self.freq_band = FrequencyBand.from_midpoint(value, 1)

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

    def get_tx_gain(self, from_pos: Position, to_pos: Position) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        azimuth, elevation = from_pos.azim_elev_to(to_pos)
        return self.get_gain(azimuth, elevation)

    def get_tx_power(self, from_pos: Position, to_pos: Position) -> float:
        """获取发射功率 (dBm)"""
        return self.transmit_power + self.get_tx_gain(from_pos, to_pos)

    def get_rx_gain(self, from_pos: Position, to_pos: Position) -> float:
        """根据方位角和俯仰角计算天线增益 (dBi)"""
        azimuth, elevation = to_pos.azim_elev_to(from_pos)
        return self.get_gain(azimuth, elevation)
