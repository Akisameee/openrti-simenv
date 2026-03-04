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
from typing import Dict, List, Set, Tuple, Optional

from hla import HLAFederate
from .base import UnitData
from .handler import UnitDataHandler
from .base_unit import BaseUnit
from ..configs import SimulationConfig
from ..base import Team
from ..interactions import (
    TerminationEvent,
    SetWaypointRequest,
    AddWaypointRequest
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
        config: SimulationConfig,
        name: str,
        team: Team,
        unit_datas: Optional[List[UnitData]] = None,
        barrier: Optional[threading.Barrier] = None,
    ) -> None:
        self.config = config
        super().__init__(
            name = name,
            rtinode_address = config.rtinode_address,
        )
        self.team = team
        self.team_config = config.team_configs[self.team]
        self.handle: Optional[FederateHandle] = None

        self.init_unit_datas = unit_datas
        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.units: Dict[int, BaseUnit] = {}

        self.mobility_manager: MobilityManager = MobilityManager()
        self.querier = AsterGDEMQuerier()
        
        self.barrier = barrier
        self.terminated: bool = False
    
    def add_unit(self, unit_data: UnitData) -> None:
        unit_data.rti_register_instance(self.rti)
        logging.info(f"注册实例: {unit_data.name} ({unit_data._instance_handle})")
        unit_data.sync_attrs(self.rti, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data

        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

        self.mobility_manager.add(unit.data.pose, unit.data.target)

    def initialize(self):
        self.connect()
        logging.info(f"已连接")
        
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}, {self.name}")

        UnitData.rti_register_class(self.rti, "*", "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)
        TerminationEvent.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent._handle, TerminationEvent.on_receive)
        SetWaypointRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWaypointRequest._handle, SetWaypointRequest.on_receive)
        AddWaypointRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(AddWaypointRequest._handle, AddWaypointRequest.on_receive)

        if self.barrier: self.barrier.wait()
        for unit_data in self.init_unit_datas:
            self.add_unit(unit_data)
        del self.init_unit_datas
        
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
        config: SimulationConfig,
        name: str,
        team: Team,
        unit_datas: Optional[List[UnitData]] = None,
        barrier: Optional[threading.Barrier] = None,
    ) -> multiprocessing.Process:
        return super().run(
            config = config,
            name = name,
            team = team,
            unit_datas = unit_datas,
            barrier = barrier,
        )