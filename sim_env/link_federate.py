import logging
from rti1516e import (
    FederateHandle
)
import threading
import multiprocessing
from typing import TYPE_CHECKING, Optional, List, Dict
if TYPE_CHECKING:
    from .configs import SimulationConfig


from .links.base import LinkData
from .links.handlers import LinkDataHandler, LinkHandler
from .radios import RadioManager
from .geos import AsterGDEMQuerier
from .base import Team
from .links.link import Link
from .units import UnitData, UnitDataHandler
from .interactions import (
    TerminationEvent,
    TransmitRequest,
    ReceiveTransmitRequest
)
from hla import HLAFederate

class LinkFederate(HLAFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        *args,
        **kwargs
    ) -> None:
        self.fid = fid
        self.config = config
        super().__init__(
            name = f"{config.federation_name}_LinkFederate_{fid}",
            rtinode_address = config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler(config.unit_datas)
        self.link_datas: LinkDataHandler = LinkDataHandler(
            config.link_datas,
            after_reflect_init=self.after_link_reflect_init
        )
        self.links: LinkHandler = LinkHandler()
        self.uids = set(
            data.uid for idx, data in enumerate(config.unit_datas)
            if idx % config.n_unit_federate == fid
        )

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)
        
        self.barrier = barrier
        self.terminated: bool = False

    def manages_link(self, link_data: LinkData) -> bool:
        return link_data.from_uid in self.uids

    def add_link(self, link_data: LinkData) -> None:
        self.link_datas[link_data._instance_handle] = link_data
        self.links[(link_data.from_uid, link_data.to_uid)] = Link(self, link_data)

    def after_link_reflect_init(self, link_data: LinkData) -> None:
        if not self.manages_link(link_data):
            return
        self.aquire_attr_ownership(link_data, {"path_loss", "sinr"}, "request")
        self.add_link(link_data)
    
    def _rti_register(self) -> None:
        self.register_class(UnitData, None, "*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)
        self.register_class(LinkData, {"path_loss", "sinr"}, "*")
        self.bind_discover_instance(LinkData, self.link_datas.on_discover)
        self.bind_remove_instance(LinkData, self.link_datas.on_remove)
        self.bind_reflect_attributes(LinkData, self.link_datas.on_reflect)

        self.register_interaction(TerminationEvent, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent, TerminationEvent.on_receive)

        self.register_interaction(TransmitRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(TransmitRequest, TransmitRequest.on_receive)
        self.register_interaction(ReceiveTransmitRequest, publish=True, subscribe=False)

    def initialize(self):
        self.connect()
        logging.info(f"已连接")
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}")

        self._rti_register()
        if self.barrier:
            self.barrier.wait()
        
        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        for link_data in self.link_datas.values():
            if link_data is not None and self.manages_link(link_data):
                self.wait_for_ownership(link_data, {"path_loss", "sinr"})
        logging.info(f"初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval
            # target_time = self.time + self.config.lookahead
            if target_time > self.config.max_run_time:
                break
            
            self.next_message_advance(target_time, wait=False)
            while not self.time_granted:
                for link in list(self.links.values()):
                    link.update()
                    self.evoke_all_callbacks()
                    if self.time_granted: break
                self.evoke_all_callbacks()
            logging.debug(f"已推进到 {self.time:4f}s")

    @classmethod
    def run(
        cls,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
    ) -> multiprocessing.Process:
        return super().run(
            fid = fid,
            config = config,
            barrier = barrier,
            name = f"{config.federation_name}_LinkFederate_{fid}"
        )
