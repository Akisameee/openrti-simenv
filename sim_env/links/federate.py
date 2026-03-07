import logging
from rti1516e import (
    FederateHandle
)
import threading
import multiprocessing
from typing import TYPE_CHECKING, Optional, List, Dict
if TYPE_CHECKING:
    from ..configs import SimulationConfig


from .base import LinkData
from .handler import LinkDataHandler
from ..radios import RadioManager
from ..geos import AsterGDEMQuerier
from ..base import Team
from ..units import UnitData, UnitDataHandler
from ..interactions import (
    TerminationEvent,
    TransmissionRequest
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

        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.link_datas: LinkDataHandler = LinkDataHandler()
        self.uids = set(
            data.uid for idx, data in enumerate(config.unit_datas)
            if idx % config.n_unit_federate == fid
        )

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)
        
        self.barrier = barrier
        self.terminated: bool = False
        
    def add_link(self, link_data: LinkData) -> None:
        link_data.rti_register_instance(self.rti)
        logging.info(f"注册实例: {link_data.name} ({link_data._instance_handle})")
        link_data.sync_attrs(self.rti, "*")
        self.link_datas[link_data._instance_handle] = link_data

    def calc_path_loss(self, link_data: LinkData) -> float:
        from_unit = self.unit_datas.uid_map[link_data.from_uid]
        to_unit = self.unit_datas.uid_map[link_data.to_uid]
        path_loss = self.radio_manager.get_path_loss(from_unit.pose, to_unit.pose, link_data.freq)
        link_data.path_loss = path_loss
        link_data.sync_attrs(self.rti, "path_loss")
        return path_loss

    def initialize(self):
        self.connect()
        logging.info(f"已连接")
        
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}")

        UnitData.rti_register_class(self.rti, None, "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)
        LinkData.rti_register_class(self.rti, "*", "*")
        self.bind_discover_instance(LinkData._handle, self.link_datas.on_discover)
        self.bind_reflect_attributes(LinkData._handle, self.link_datas.on_reflect)
        TerminationEvent.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent._handle, TerminationEvent.on_receive)
        TransmissionRequest.rti_register_class(self.rti, publish=True, subscribe=True)
        self.bind_receive_interaction(TransmissionRequest._handle, TransmissionRequest.on_receive)

        if self.barrier: self.barrier.wait()
        for unit_data_from in self.config.unit_datas:
            if unit_data_from.uid in self.uids:
                for unit_data_to in self.config.unit_datas:
                    if unit_data_from.uid >= unit_data_to.uid: continue
                    if unit_data_from.protocol_type.support(unit_data_to.protocol_type) and \
                        unit_data_from.team == unit_data_to.team and \
                        unit_data_from.pose.distance(unit_data_to.pose) < self.config.max_comm_range:
                        link_data = LinkData.model_construct_fast(
                            lid = len(self.link_datas),
                            name = f"{unit_data_from.name}-{unit_data_to.name}",
                            from_uid = unit_data_from.uid,
                            to_uid = unit_data_to.uid,
                            protocol_type = unit_data_from.protocol_type,
                            distance = unit_data_from.pose.distance(unit_data_to.pose),
                            freq = 100000,
                        )
                        self.add_link(link_data)
        
        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info(f"初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval
            if target_time > self.config.max_run_time:
                break
            self.time_advance(target_time)
            logging.debug(f"已推进到 {self.time:.1f}s")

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