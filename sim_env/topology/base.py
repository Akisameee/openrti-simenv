from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, Type
if TYPE_CHECKING:
    from ..units import BaseUnit
from ..messages import HeartbeatMessage, TopologyMessage
from ..radios import FrequencyBand

class BaseTopologyManager(ABC):
    """拓扑管理器基类"""
    heartbeat_message_cls: ClassVar[Type["HeartbeatMessage"]]
    topology_message_cls: ClassVar[Type["TopologyMessage"]]

    def __init__(self, unit: "BaseUnit"):
        self.unit = unit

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
