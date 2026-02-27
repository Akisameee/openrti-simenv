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
from ..interactions import SetWayponitRequest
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

        self.mobility_manager: MobilityManager = MobilityManager(
            poses=[unit.data.pose for unit in self.units.values()],
            targets=[unit.data.target for unit in self.units.values()]
        )
        self.querier = AsterGDEMQuerier()
        
        self.barrier = barrier
    
    def add_unit(self, unit_data: UnitData) -> None:
        unit_data.rti_register_instance(self.rti)
        logging.info(f"注册实例: {unit_data.name}({unit_data._instance_handle})")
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
        if self.barrier: self.barrier.wait()

        UnitData.rti_register_class(self.rti, "*", "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)
        SetWayponitRequest.rti_register_class(self.rti, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWayponitRequest._handle, SetWayponitRequest.on_receive)

        for unit_data in self.init_unit_datas:
            self.add_unit(unit_data)
        
        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        
        logging.info(f"初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while True:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval

            self.mobility_manager.update(self.config.update_interval)
            time.sleep(0.1)
            for unit in self.units.values():
                # unit.update()
                # unit._handle_mobility_update()
                unit.data.sync_attrs(self.rti, "pose")

            self.time_advance(target_time)
            logging.info(f"已推进到 {self.time:.1f}s")

            if self.time > 100.0:
                break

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