import os
from concurrent.futures import Future
from collections import deque
from typing import TYPE_CHECKING, Generator, Any, Type, List, Literal, ClassVar, Callable
if TYPE_CHECKING:
    from sim_env.units.base_unit import BaseUnit

from .federate import LinkFederate
from sim_env.base import *
from sim_env.messages import *
from sim_env.utils import *
from sim_env.radios import *

class Link:
    """通信链路"""

    def __init__(
        self,
        federate: "LinkFederate",
        lid: int,
        name: str,
        from_unit: "BaseUnit",
        to_unit: "BaseUnit",
        freq_band: "FrequencyBand",
        start_ptr: int = None,
        **kwargs
    ):
        self.federate = federate
        self.config = federate.config
        self.logger = federate.logger
        self.lid = lid
        self.name = name

        self.from_unit = from_unit
        self.to_unit = to_unit
        self.team = from_unit.team
        self.team_config = federate.team_configs[self.team]
        
        self.radio_manager = federate.radio_manager
        self.freq_band = freq_band
        self.protocol_type = freq_band.protocol_type

        self.freq_hop_table = self.from_unit.freq_hop_tables[freq_band]
        self.start_ptr = random.randint(0, self.freq_hop_table .seq_len - 1) if start_ptr is None else start_ptr

        self.path_loss_record = self.radio_manager.add_record_from_link(self)
        self.transmit_interval = self.config.transmit_interval

        self.enable_protocol_sim: bool = self.config.enable_protocol_sim

        self.transmit_record: TransmitRecord = None
        self.transmit_count: int = 0
        self.transmit_success_count: int = 0
        
        self.federate.process(self.transmit_loop())

    @property
    def distance(self) -> float:
        return self.from_unit.pose.distance(self.to_unit.pose)
    
    @property
    def available(self) -> bool:
        if not self.from_unit.alive or not self.to_unit.alive:
            return False
        if self.distance > self.config.max_comm_range:
            return False
        return True
    
    @property
    def freq(self) -> float:
        from_freq = self.from_unit.get_freq(self)
        to_freq = self.to_unit.get_freq(self)
        assert from_freq == to_freq
        return from_freq
    
    def get_path_loss(self, freq: float) -> float:
        return self.radio_manager.get_path_loss(
            self.from_unit, self.to_unit, freq
        )

    def get_sinr(self, reverse: bool, freq: float) -> float:
        """计算 SINR"""
        from_unit = self.from_unit if not reverse else self.to_unit
        to_unit = self.to_unit if not reverse else self.from_unit
        return self.radio_manager.get_sinr(
            from_unit, to_unit, freq
        )
    
    def simulate_transmission(
        self,
        packet: Packet,
        record: TransmitRecord
    ) -> Future:
        if packet.payload is None:
            message_type, payload = packet.message.to_payload(self.protocol_type)
        else:
            message_type, payload = "", packet.payload
        future = self.protocol_sim_client.simulate_transmission_simple(
            rid=packet.pid,
            protocol_type=self.protocol_type,
            message_type=message_type,
            payload=payload,
            sinr=record.sinr
        )
        return self._future_manager.submit_future(
            future, callbacks=[self._get_callback(record)]
        )
    
    def protocol_conversion(
        self,
        packet: Packet,
        record: TransmitRecord
    ) -> Future:
        assert packet.payload is not None
        message_type, payload = packet.message.to_payload(self.protocol_type)
        future = self.protocol_sim_client.protocol_conversion(
            rid=packet.pid,
            protocol_type_input=packet.protocol_type,
            protocol_type_output=self.protocol_type,
            payloads=[packet.payload],
            sinr=record.sinr,
            **{k: str(v) for k, v in payload.items()}
        )
        return self._future_manager.submit_future(
            future, callbacks=[self._get_callback(record)]
        )
    
    def _get_callback(self, record: TransmitRecord) -> Callable[[Tuple[bytes, bool]], None]:
        def callback(result: Tuple[bytes, bool]) -> None:
            record.payload, record.success = result
        return callback
    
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
        packet: "Packet",
        reverse: bool = False
    ) -> None:
        """将传输任务加入队列"""
        if not self.available:
            return
        self.transmit_queue.put((packet, reverse))

    def update(self) -> None:
        self.from_unit.update_link(self)
        self.to_unit.update_link(self)
        self.radio_manager.add_record_from_link(self)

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

