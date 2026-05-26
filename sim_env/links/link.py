from rti1516e import (
    InvalidLogicalTime
)
import logging
from concurrent.futures import Future
from collections import deque
from typing import TYPE_CHECKING, Generator, Any, Type, List, Literal, ClassVar, Callable
if TYPE_CHECKING:
    from ..transmit_federate import TransmitFederate

from ..base import *
from ..messages import *
from .base import LinkData
from ..interactions import (
    RadioEmission, TransmitRequest, ReceiveTransmitRequest
)

class Link:
    """通信链路"""

    def __init__(
        self,
        federate: "TransmitFederate",
        link_data: LinkData
    ):
        self.federate = federate
        self.config = federate.config
        self.data = link_data
        self.radio_manager = federate.radio_manager

        self.transmit_count: int = 0
        self.transmit_success_count: int = 0

    @property
    def from_unit(self):
        return self.federate.unit_datas.uid_map[self.data.from_uid]

    @property
    def to_unit(self):
        return self.federate.unit_datas.uid_map[self.data.to_uid]

    @property
    def edge(self) -> tuple[int, int]:
        return (self.data.from_uid, self.data.to_uid)
    
    def update(self) -> None:
        if self.config.n_topology_federate > 0 and not self.data.active:
            return
        self.data.distance = self.from_unit.pose.distance(self.to_unit.pose)
        self.data.path_loss = self.radio_manager.get_path_loss(
            self.from_unit.pose, self.to_unit.pose, self.data.freq
        )
        if self.federate.ambassador.isAttributeOwnedByFederate(
            self.data._instance_handle,
            LinkData._attrs_to_handles["path_loss"]
        ):
            self.data.sync_attrs(self.federate.ambassador, {"distance", "path_loss"})

    def get_sinr(self, reverse: bool, freq: int, emission: RadioEmission) -> float:
        """计算 SINR"""
        from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        return self.radio_manager.get_sinr(
            from_unit,
            to_unit,
            freq,
            emission,
            self.federate.unit_datas.uid_map,
        )

    def transmit(
        self,
        packet: Union["TransmitRequest"],
        reverse: bool = False,
    ) -> None:
        if self.config.n_topology_federate > 0 and not self.data.active:
            return
        # from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        
        # if not self.freq_band.in_range(packet.freq):
        #     self.logger.warning(f"{self.lid} 发送数据包 {packet.freq} 超出频率范围")

        delay = self.config.lookahead * 2
        emission = RadioEmission.model_construct_fast(
            start_time=packet.time,
            end_time=packet.time + delay,
            from_uid=packet.from_uid,
            freq=packet.freq,
        )
        self.federate.queue_radio_emission(emission)
        self.federate.send(emission)
        sinr = self.get_sinr(reverse, packet.freq, emission)

        success = True if sinr > -20 else False

        self.transmit_count += 1
        if success:
            # logging.info(f"LogicalTime: {self.federate.logical_time}, Lookahead: {self.federate.lookahead}")
            request = ReceiveTransmitRequest.model_construct_fast(
                time = packet.time + delay,
                from_uid = packet.from_uid,
                to_uids = packet.to_uids,
                receive_uid = to_unit.uid,
                cast_type = packet.cast_type,
                freq = packet.freq,
                message_type = packet.message_type,
                payload = packet.payload
            )
            try:
                self.federate.send(
                    request,
                    target_time=max(
                        self.federate.time + self.federate.lookahead,
                        packet.time + delay
                    )
                )
            except InvalidLogicalTime as e:
                logging.error(str(e))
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
        del self.federate.links[self.edge]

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
