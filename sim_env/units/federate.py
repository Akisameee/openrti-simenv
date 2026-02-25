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
import threading
import multiprocessing
from typing import Dict, List, Set, Tuple, Optional

from hla import HLAFederate
from .base import UnitData
from .base_unit import BaseUnit
from ..configs import SimulationConfig
from ..base import Team

from ..mobility import MobilityManager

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
        self.unit_datas: Dict[ObjectInstanceHandle, UnitData] = {}
        self.units: Dict[int, BaseUnit] = {}
        self.mobility_manager: MobilityManager = MobilityManager(
            poses=[unit.data.pose for unit in self.units.values()],
            targets=[unit.data.target for unit in self.units.values()]
        )

        self.barrier = barrier

    def discoverObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theObjectClass: ObjectClassHandle,
        theObjectInstanceName: str,
        *args, **kwargs
    ) -> None:
        match theObjectClass:
            case UnitData._handle:
                logging.info(f"发现节点实例: {theObjectInstanceName}")
                self.unit_datas[theObject] = None
            case _:
                logging.warning(f"发现未知实例: {theObjectInstanceName}")

    def removeObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theRemoveInfo: Dict
    ) -> None:
        logging.info(f"对象被移除: {theObject}")

    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributeValues: Set[Tuple[AttributeHandle, bytes]],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReflectInfo: Dict
    ) -> None:
        if theObject in self.unit_datas:
            if self.unit_datas[theObject] is None:
                unit_data = UnitData.from_attrs(theAttributeValues, theObject)
                self.unit_datas[theObject] = unit_data
            else:
                self.unit_datas[theObject].decode(theAttributeValues)
    
    def add_unit(self, unit_data: UnitData) -> None:
        unit_data.rti_register_instance(self.rti)
        logging.info(f"注册实例: {unit_data.name}({unit_data._instance_handle})")
        unit_data.sync_attrs(self.rti, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data

        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

        self.mobility_manager.add(unit.data.pose, unit.data.target)

    def initialize(self) -> FederateHandle:
        self.connect()
        logging.info(f"已连接")
        if self.barrier:
            self.barrier.wait()
        
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}, {self.name}")

        UnitData.rti_register_class(self.rti, "*", "*")
        for unit_data in self.init_unit_datas:
            self.add_unit(unit_data)
        
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)

        logging.info(f"初始化完成")
        return self.handle

    def _run(self) -> None:
        logging.info(f"开始运行")
        try:
            self.initialize()
            self.wait_sync_point("ReadyToRun")

            while True:
                self.evoke_all_callbacks()
                target_time = self.time + self.config.update_interval
                self.mobility_manager.update(self.config.update_interval)
                for unit in self.units.values():
                    unit.data.sync_attrs(self.rti, "pose")
                self.time_advance(target_time)
                logging.info(f"已推进到 {self.time:.1f}s")
                if self.time > 1.0:
                    break

        except Exception as e:
            logging.error(f"运行错误: {e}")
        finally:
            try:
                self.resign()
                logging.info(f"已退出联邦")
            except Exception as e:
                logging.error(f"退出联邦错误: {e}")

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