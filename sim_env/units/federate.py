from rti1516e import (
    FederateHandle
)
import logging
import time
import random
import threading
import multiprocessing
from typing import Dict, List, Optional

from ..hla import HLAFederate
from .base import UnitData
from .base_unit import BaseUnit
from ..configs import SimulationConfig
from ..base import Team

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

        self.unit_datas: Dict[int, UnitData] = {}
        self.units: Dict[int, BaseUnit] = {}
        if unit_datas:
            for unit_data in unit_datas:
                self.add_unit(unit_data)

        self.barrier = barrier

    def add_unit(self, unit_data: UnitData) -> None:
        self.unit_datas[unit_data.uid] = unit_data
        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

    def initialize(self) -> FederateHandle:
        self.connect()
        logging.info(f"已连接")
        if self.barrier:
            self.barrier.wait()
        
        self.handle = self.join_federation(self.config.federation_name)
        logging.info(f"已加入联邦: {self.config.federation_name}, {self.name}")

        self.register_object_cls(UnitData, "*", "*")
        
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
                target_time = self.time + self.config.update_interval
                # time.sleep(random.uniform(0.01, 0.1))
                self.time_advance(target_time)
                logging.info(f"已推进到 {self.time:.1f}s")
                if self.time > 20.0:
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