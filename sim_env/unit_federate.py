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
from typing import TYPE_CHECKING, Dict, List, Set, Tuple, Optional, Callable
if TYPE_CHECKING:
    from .configs import SimulationConfig

from hla import HLAFederate
from .units.base import UnitData
from .units.handler import UnitDataHandler
from .units.base_unit import BaseUnit
from .interactions import (
    TerminationEvent,
    SetWaypointRequest,
    AddWaypointRequest,
    TransmitRequest,
    ReceiveTransmitRequest
)
from .mobility import MobilityManager
from .geos import AsterGDEMQuerier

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

        self.unit_datas: UnitDataHandler = UnitDataHandler(
            after_reflect_init=self.after_reflect_init
        )
        self.units: Dict[int, BaseUnit] = {}

        self.mobility_manager: MobilityManager = MobilityManager()
        self.querier = AsterGDEMQuerier()
        
        self.barrier = barrier
        self.terminated: bool = False

    def after_reflect_init(self, unit_data: UnitData) -> None:
        if unit_data.uid % self.config.n_unit_federate == self.fid:
            # 从 MonitorFederate 接管实例属性的所有权
            self.aquire_attr_ownership(unit_data, "*", "request")
            unit = BaseUnit.from_data(self, unit_data)
            self.units[unit.data.uid] = unit
            self.mobility_manager.add(unit.data.pose, unit.data.target)
    
    def add_unit(self, unit_data: UnitData) -> None:
        self.register_instance(unit_data)
        logging.debug(f"注册实例: {unit_data.name} ({unit_data._instance_handle})")
        unit_data.sync_attrs(self.ambassador, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data

        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

        self.mobility_manager.add(unit.data.pose, unit.data.target)

    def _rti_register(self) -> None:
        self.register_class(UnitData, "*", "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData._handle, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)

        self.register_interaction(TerminationEvent, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent._handle, TerminationEvent.on_receive)
        self.register_interaction(SetWaypointRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWaypointRequest._handle, SetWaypointRequest.on_receive)
        self.register_interaction(AddWaypointRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(AddWaypointRequest._handle, AddWaypointRequest.on_receive)

        self.register_interaction(TransmitRequest, publish=True, subscribe=False)
        self.bind_receive_interaction(TransmitRequest._handle, TransmitRequest.on_receive)
        self.register_interaction(ReceiveTransmitRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(ReceiveTransmitRequest._handle, ReceiveTransmitRequest.on_receive)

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
        # for unit_data in self.unit_datas.values():
        #     if unit_data.uid % self.config.n_unit_federate == self.fid:
        #         # 从 MonitorFederate 接管实例属性的所有权
        #         self.aquire_attr_ownership(unit_data, "*", "request")
        #         unit = BaseUnit.from_data(self, unit_data)
        #         self.units[unit.data.uid] = unit
        #         self.mobility_manager.add(unit.data.pose, unit.data.target)

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info(f"初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        timestep = 0
        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval
            # target_time = self.time + self.config.lookahead
            if target_time > self.config.max_run_time:
                break
            
            if int(self.time / self.config.update_interval) > timestep:
                timestep = int(self.time / self.config.update_interval)
                self.mobility_manager.update(self.config.update_interval)
                for unit in self.units.values():
                    unit.update()
                    unit.data.sync_attrs(self.ambassador, "pose")
            self.next_message_advance(target_time)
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
            name = f"{config.federation_name}_UnitFederate_{fid}"
        )
