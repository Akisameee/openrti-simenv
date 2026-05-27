from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, Type
if TYPE_CHECKING:
    from ..units import BaseUnit
from ..messages import HeartbeatMessage, TopologyMessage
from ..radios import FrequencyBand, AntennaType

class BaseTopologyManager(ABC):
    """拓扑管理器基类"""
    heartbeat_message_cls: ClassVar[Type["HeartbeatMessage"]]
    topology_message_cls: ClassVar[Type["TopologyMessage"]]

    def __init__(self, unit: "BaseUnit"):
        self.unit = unit
        antennas = self.unit.data.antennas
        if not antennas:
            raise ValueError(f"{self.unit.data.name} 缺少组网天线 idx=0")
        self.networking_antenna = antennas[0]
        if self.networking_antenna.type != AntennaType.OMNI:
            raise ValueError(f"{self.unit.data.name} 组网天线 idx=0 不是 OMNI")
        if self.networking_antenna.idx != 0:
            raise ValueError(f"{self.unit.data.name} 组网天线 idx 不为 0")

    def set_antenna_channel(self, idx: int, freq_band: FrequencyBand, target_uid: int) -> None:
        """为目标分配信道"""
        antennas = self.unit.data.antennas
        if idx >= len(antennas):
            raise IndexError(f"天线索引 {idx} 超出范围")
        antenna = antennas[idx]
        antenna.freq_band = freq_band
        antenna.target_uid = target_uid

    def unset_antenna_channel(self, idx: int) -> None:
        """取消天线信道"""
        antennas = self.unit.data.antennas
        if 0 <= idx < len(antennas):
            antenna = antennas[idx]
            antenna.freq_band = FrequencyBand.empty()
            antenna.target_uid = -1
            return
        raise IndexError(f"天线索引 {idx} 超出范围")

    @abstractmethod
    def on_receive_heartbeat(self, heartbeat_message: "HeartbeatMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def on_receive_topology(self, topology_message: "TopologyMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def update(self):
        raise NotImplementedError
