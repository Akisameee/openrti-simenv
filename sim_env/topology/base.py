from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, Type
if TYPE_CHECKING:
    from ..units import BaseUnit
from ..messages import HeartbeatMessage, TopologyMessage

class BaseTopologyManager(ABC):
    """拓扑管理器基类"""
    heartbeat_message_cls: ClassVar[Type["HeartbeatMessage"]]
    topology_message_cls: ClassVar[Type["TopologyMessage"]]

    def __init__(self, unit: "BaseUnit"):
        self.unit = unit

    @abstractmethod
    def on_receive_heartbeat(self, heartbeat_message: "HeartbeatMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def on_receive_topology(self, topology_message: "TopologyMessage") -> None:
        raise NotImplementedError

    @abstractmethod
    def update(self):
        raise NotImplementedError
