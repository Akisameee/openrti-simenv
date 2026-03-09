import os
from concurrent.futures import Future
from collections import deque
from typing import TYPE_CHECKING, Generator, Any, Type, List, Literal, ClassVar, Callable
if TYPE_CHECKING:
    from .federate import LinkFederate

from ..base import *
from ..messages import *
from .base import LinkData
from ..interactions import TransmissionRequest, ReceiveRequest

class Link:
    """通信链路"""

    def __init__(
        self,
        federate: "LinkFederate",
        link_data: LinkData
    ):
        self.federate = federate
        self.config = federate.config
        self.data = link_data
        self.radio_manager = federate.radio_manager

        self.from_unit = federate.unit_datas.uid_map[link_data.from_uid]
        self.to_unit = federate.unit_datas.uid_map[link_data.to_uid]

        self.transmit_count: int = 0
        self.transmit_success_count: int = 0
    
    def update(self) -> None:
        self.data.distance = self.from_unit.pose.distance(self.to_unit.pose)
        self.data.path_loss = self.radio_manager.get_path_loss(
            self.from_unit.pose, self.to_unit.pose, self.data.freq
        )
        self.data.sync_attrs(self.federate.rti, "path_loss")

    def get_sinr(self, reverse: bool, freq: float) -> float:
        """计算 SINR"""
        from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        return self.radio_manager.get_sinr(
            from_unit, to_unit, freq
        )
    
    def _transmit(
        self,
        packet: Packet,
        reverse: bool = False
    ):
        """发送数据包"""
        from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        
        if packet.freq is None:
            raise ValueError("数据包未指定频率")
        if not self.freq_band.in_range(packet.freq):
            self.logger.warning(f"{self.lid} 发送数据包 {packet.freq} 超出频率范围")

        delay = self.config.update_interval / 10
        sinr = self.get_sinr(reverse, packet.freq)

        self.transmit_record.success = True if sinr > -20 else False
        self.radio_manager.records.add(self.transmit_record)

        yield self.transmit_record.destroy_event

        packet.protocol_type = self.protocol_type
        packet.payload = self.transmit_record.payload
        self.transmit_count += 1
        if self.transmit_record.success:
            to_unit.receive_packet(packet)
            self.transmit_success_count += 1

    def transmit_loop(self):
        while True:
            packet, reverse = yield self.transmit_queue.get()
            if packet is None:
                return
            yield from self._transmit(packet, reverse)
            yield self.federate.timeout(self.transmit_interval)
            # if self.transmit_count >= 20:
            #     self.from_unit.hop(self.freq_band)
            #     self.to_unit.hop(self.freq_band)
            #     self.transmit_count = 0

    def transmit(
        self,
        packet: "TransmissionRequest",
        reverse: bool = False
    ) -> None:
        # from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        
        if packet.freq is None:
            raise ValueError("数据包未指定频率")
        # if not self.freq_band.in_range(packet.freq):
        #     self.logger.warning(f"{self.lid} 发送数据包 {packet.freq} 超出频率范围")

        delay = self.config.lookahead
        sinr = self.get_sinr(reverse, packet.freq)

        success = True if sinr > -20 else False
        
        self.transmit_count += 1
        if success:
            request = ReceiveRequest.model_construct_fast(
                time = packet.time + delay,
                from_uid = packet.from_uid,
                to_uid = to_unit.uid,
                message_type = packet.message_type,
                payload = packet.payload
            )
            request.send(self.federate.rti)
            self.transmit_success_count += 1

    def remove(self) -> None:
        self.transmit_queue.items.clear()
        self.transmit_queue.put((None, None))
        self.path_loss_record.destroy()
        self.from_unit.remove_link(self)
        self.to_unit.remove_link(self)
        self.federate.team_graphs[self.from_unit.team].remove_edge(
            self.from_unit.uid, self.to_unit.uid
        )
        del self.federate.links[self.lid]

    # def to_dict(self, mode: Literal["full", "minimal"] = "full") -> Dict[str, Any]:
    #     packet_loss_rate = None
    #     if self.transmit_success_count > 0:
    #         packet_loss_rate = (self.transmit_count - self.transmit_success_count) / self.transmit_count
    #     data = {
    #         "lid": self.lid,
    #         "name": self.name,
    #         "from_uid": self.from_unit.uid,
    #         "to_uid": self.to_unit.uid,
    #         "protocol_type": self.protocol_type.value,
    #         "freq_band": self.freq_band.name,
    #         "freq": self.from_unit.get_freq(self),
    #         "path_loss": self.get_path_loss(self.freq),
    #         "packet_loss_rate": packet_loss_rate,
    #     }
    #     if self.transmit_record is not None and self.transmit_record in self.federate.radio_manager.records:
    #         record_data = self.transmit_record.model_dump()
    #         data["sinr"] = record_data.get("sinr", None)
    #         data["payload"] = record_data.get("payload", None)
    #         data["success"] = record_data.get("success", None)
    #     return data
    
    # @classmethod
    # def from_dict(
    #     cls: Type["Link"],
    #     env: "SimEnv",
    #     **kwargs
    # ) -> "Link":
    #     lid = kwargs.get("lid", env.unused_lid)
    #     from_unit = env.units[kwargs["from_uid"]]
    #     to_unit = env.units[kwargs["to_uid"]]
    #     name = kwargs.get("name", f"{from_unit.name}->{to_unit.name}")
    #     team_config = env.team_configs[from_unit.team]
    #     freq_band = next(
    #         freq_band for freq_band in team_config.freq_bands
    #         if freq_band.name == kwargs["freq_band"]
    #     )
    #     start_ptr = kwargs.get("ptr", None)
        
    #     return cls(
    #         federate=env,
    #         lid=lid,
    #         name=name,
    #         from_unit=from_unit,
    #         to_unit=to_unit,
    #         freq_band=freq_band,
    #         start_ptr=start_ptr,
    #     )

