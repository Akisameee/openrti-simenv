from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

    FederationExecutionAlreadyExists
)
import logging
import multiprocessing
from pydantic import BaseModel, ConfigDict
from typing import Dict, List, Tuple, Set, Any, Optional

from hla import HLAFederate
from .base import Team
from .configs import SimulationConfig
from .units import UnitFederate, UnitData, UnitType, UnitDataHandler
from .links import LinkFederate

multiprocessing.set_start_method('spawn', force=True)


class HLAFederateInstance(BaseModel):
    name: str
    process: multiprocessing.Process
    handle: Optional[FederateHandle] = None
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)


class MonitorFederate(HLAFederate):
    def __init__(
        self,
        config: SimulationConfig,
        fom_path: str = "./sim_env/simenv.xml"
    ) -> None:
        super().__init__(
            name=config.federation_name,
            rtinode_address=config.rtinode_address
        )
        self.config = config
        self.n_process = sum(team_config.n_unit_federate for team_config in self.config.team_configs.values())
        self.barrier = multiprocessing.Barrier(self.n_process + 1)
        self.fom_path = fom_path
    
        self.federates: Dict[str, HLAFederateInstance] = {}
        self.unit_datas: UnitDataHandler = UnitDataHandler()

        self.terminated: bool = False
        self.winner: Optional[Team] = None

    def announceSynchronizationPoint(self, label: str, tag: Any):
        self.rti.synchronizationPointAchieved(label)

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

    @property
    def alive_units(self) -> List[UnitData]:
        return [unit for unit in self.unit_datas.values() if unit.alive]

    def get_units(
        self,
        team: Team = None,
        unit_type: UnitType = None,
        alive: bool = None
    ) -> List[UnitData]:
        unit_datas = [d for d in self.unit_datas.values() if d]
        if team is not None:
            unit_datas = [unit for unit in unit_datas if unit.team == team]
        if unit_type is not None:
            unit_datas = [unit for unit in unit_datas if unit.type == unit_type]
        if alive is not None:
            unit_datas = [unit for unit in unit_datas if unit.alive == alive]
        return unit_datas

    def initialize(self) -> None:
        self.connect()
        try:
            self.create_federation(self.config.federation_name, self.fom_path)
            logging.info(f"创建联邦 {self.config.federation_name} 成功")
        except FederationExecutionAlreadyExists: pass
        self.join_federation(self.config.federation_name)
        logging.info(f"加入联邦 {self.config.federation_name} 成功")

        UnitData.rti_register_class(self.rti, "*", "*")
        self.add_handler(UnitData._handle, self.unit_datas)
        self.enable_time_constrained()
        self.time_granted = True
        self.time = 0.0

        for team, team_config in self.config.team_configs.items():
            for idx in range(team_config.n_unit_federate):
                federate_name = f"{self.name}_UnitFederate_{team.name}_{idx}"
                process = UnitFederate.run(
                    config=self.config,
                    name=federate_name,
                    team=team,
                    unit_datas=[
                        unit_data for unit_data in self.config.unit_datas
                        if unit_data.team == team
                    ],
                    barrier=self.barrier
                )
                process.start()
                self.federates[federate_name] = HLAFederateInstance(
                    name=federate_name,
                    process=process
                )
                logging.info(f"启动单元联邦 {federate_name} 成功")
            for idx in range(team_config.n_link_federate):
                pass

        self.barrier.wait()
        self.evoke_all_callbacks()
        self.register_sync_point("ReadyToRun")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("ReadyToRun")
        
        while any(f.process.is_alive() for f in self.federates.values()):
            self.evoke_all_callbacks()
            self.time_advance(self.time + self.config.update_interval)
        for handle, unit_data in self.unit_datas.items():
            logging.info(f"{handle}, {unit_data}")