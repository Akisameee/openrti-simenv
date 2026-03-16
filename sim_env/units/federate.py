from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
import time
import random
import time
import threading
import multiprocessing
from typing import TYPE_CHECKING, Dict, List, Set, Tuple, Optional
if TYPE_CHECKING:
    from ..configs import SimulationConfig

from hla import HLAFederate
from .base import UnitData
from .handler import UnitDataHandler
from .base_unit import BaseUnit
from ..base import Team
from ..interactions import (
    TerminationEvent,
    SetWaypointRequest,
    AddWaypointRequest,
    HeartbeatRequest,
    ReceiveHeartbeatRequest,
    TransmitRequest,
    ReceiveTransmitRequestRequest
)
from ..mobility import MobilityManager
from ..geos import AsterGDEMQuerier

logging.basicConfig(
    level=logging.INFO,
    format='[%(processName)s] %(message)s',
    datefmt='%H:%M:%S'
)

class UnitFederate(HLAFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        *args,
        **kwargs
    ) -> None:
        self.config = config
        self.fid = fid
        super().__init__(
            name = f"{config.federation_name}_UnitFederate_{fid}",
            rtinode_address = config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.units: Dict[int, BaseUnit] = {}

        self.mobility_manager: MobilityManager = MobilityManager()
        self.querier = AsterGDEMQuerier()
        
        self.barrier = barrier
        self.terminated: bool = False
    
    def add_unit(self, unit_data: UnitData) -> None:
        unit_data.rti_register_instance(self.rti)
        logging.debug(f"注册实例: {unit_data.name} ({unit_data._instance_handle})")
        unit_data.sync_attrs(self.rti, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data

        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

        self.mobility_manager.add(unit.data.pose, unit.data.target)

    def _rti_register(self) -> None:
        UnitData.rti_register_class(self.rti, "*", "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData._handle, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)
        TerminationEvent.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent._handle, TerminationEvent.on_receive)
        SetWaypointRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWaypointRequest._handle, SetWaypointRequest.on_receive)
        AddWaypointRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(AddWaypointRequest._handle, AddWaypointRequest.on_receive)
        HeartbeatRequest.rti_register_class(self.rti, publish=True, subscribe=False)
        self.bind_receive_interaction(HeartbeatRequest._handle, HeartbeatRequest.on_receive)
        TransmitRequest.rti_register_class(self.rti, publish=True, subscribe=False)
        self.bind_receive_interaction(TransmitRequest._handle, TransmitRequest.on_receive)
        ReceiveTransmitRequestRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(ReceiveTransmitRequestRequest._handle, ReceiveTransmitRequestRequest.on_receive)

    def initialize(self):
        self.connect()
        logging.info(f"已连接")
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}")

        self._rti_register()
        if self.barrier:
            self.barrier.wait()
        for idx, unit_data in enumerate(self.config.unit_datas):
            if idx % self.config.n_unit_federate == self.fid:
                self.add_unit(unit_data)
        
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

            self.mobility_manager.update(self.config.update_interval)
            for unit in self.units.values():
                unit.update()
                # unit._handle_mobility_update()
                unit.data.sync_attrs(self.rti, "pose")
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
            name = f"{config.federation_name}_UnitFederate_{fid}"
        )