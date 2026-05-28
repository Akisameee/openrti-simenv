from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, Type
if TYPE_CHECKING:
    from ..units import BaseUnit
from ..messages import HeartbeatMessage, TopologyMessage
from ..mobility import Position
from ..radios import FrequencyBand

class BaseTopologyManager(ABC):
    """拓扑管理器基类"""
    heartbeat_message_cls: ClassVar[Type["HeartbeatMessage"]]
    topology_message_cls: ClassVar[Type["TopologyMessage"]]

    def __init__(self, unit: "BaseUnit"):
        self.unit = unit
        if not self.unit.data.txids:
            raise ValueError(f"{self.unit.data.name} 缺少组网发射机")
        if not self.unit.data.rxids:
            raise ValueError(f"{self.unit.data.name} 缺少组网接收机")
        self.networking_txid = self.unit.data.txids[0]
        self.networking_rxid = self.unit.data.rxids[0]

    def set_radio_channel(self, txid: int, rxid: int, freq_band: FrequencyBand, target_uid: int) -> None:
        """为目标分配信道"""
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        transmitter.freq_band = freq_band
        transmitter.target_uid = target_uid
        receiver.freq_band = freq_band
        receiver.target_uid = target_uid
        transmitter.sync_attrs(self.unit.federate.ambassador, {"freq_band", "target_uid"})
        receiver.sync_attrs(self.unit.federate.ambassador, {"freq_band", "target_uid"})

    def unset_radio_channel(self, txid: int, rxid: int) -> None:
        """取消天线信道"""
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        transmitter.freq_band = FrequencyBand.empty()
        transmitter.target_uid = -1
        receiver.freq_band = FrequencyBand.empty()
        receiver.target_uid = -1
        transmitter.sync_attrs(self.unit.federate.ambassador, {"freq_band", "target_uid"})
        receiver.sync_attrs(self.unit.federate.ambassador, {"freq_band", "target_uid"})

    def point_radio_channel(self, txid: int, rxid: int, target: Position) -> None:
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        azim_elev = self.unit.data.pose.azim_elev_to(target)
        transmitter.attitude.azim_elev = azim_elev
        receiver.attitude.azim_elev = azim_elev
        transmitter.sync_attrs(self.unit.federate.ambassador, "attitude")
        receiver.sync_attrs(self.unit.federate.ambassador, "attitude")

    @abstractmethod
    def on_receive_heartbeat(self, heartbeat_message: "HeartbeatMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def on_receive_topology(self, topology_message: "TopologyMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def update(self):
        raise NotImplementedError
