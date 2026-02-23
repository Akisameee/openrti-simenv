from rti1516e import (
    FederateHandle
)
import threading
import multiprocessing
from typing import Dict, List, Optional

from ..hla import HLAFederate
from .base import UnitData
from .base_unit import BaseUnit
from ..configs import SimulationConfig
from ..base import Team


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
        if self.barrier:
            self.barrier.wait()
        
        self.handle = self.join_federation(self.config.federation_name)

        self.register_object_cls(UnitData, "*", "*")
        
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)

        self.initialized = True
        return self.handle

    def _run(self) -> None:
        try:
            self.initialize()
            self.sync("ReadyToRun")

            while True:
                target_time = self.time + self.config.update_interval
                self.time_advance(target_time)
                if self.time > 20.0:
                    break

        except Exception as e:
            self.logger.error(f"运行错误: {e}")
        finally:
            try:
                self.resign()
                self.logger.info(f"已退出联邦")
            except:
                self.logger.error(f"退出联邦错误: {e}")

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
            cls,
            config = config,
            name = name,
            team = team,
            unit_datas = unit_datas,
            barrier = barrier,
        )