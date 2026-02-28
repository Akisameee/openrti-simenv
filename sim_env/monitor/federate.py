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
import time
import multiprocessing
from pydantic import BaseModel, ConfigDict
from typing import Dict, List, Tuple, Set, Any, Optional

from hla import HLAFederate
from ..interactions import SetWayponitRequest
from ..base import Team
from ..mobility import Pose
from ..configs import SimulationConfig
from ..units import UnitFederate, UnitData, UnitType, UnitDataHandler
from ..links import LinkFederate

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

        self.paused: bool = True
        self.terminated: bool = False
        self.winner: Optional[Team] = None

    @property
    def alive_units(self) -> List[UnitData]:
        return [unit for unit in self.unit_datas.values() if unit.alive]

    def get_units(
        self,
        team: Team = None,
        unit_type: UnitType = None,
        alive: bool = None
    ) -> List[UnitData]:
        unit_datas = self.unit_datas.available_units
        if team is not None:
            unit_datas = [unit for unit in unit_datas if unit.team == team]
        if unit_type is not None:
            unit_datas = [unit for unit in unit_datas if unit.type == unit_type]
        if alive is not None:
            unit_datas = [unit for unit in unit_datas if unit.alive == alive]
        return unit_datas
    
    def play(self) -> None:
        if self.paused:
            self.paused = False
            logging.info("仿真环境开始运行")

    def pause(self) -> None:
        if not self.paused:
            self.paused = True
            logging.info("仿真环境暂停运行")

    def set_waypoint(self, uids: List[int], waypoint: Pose) -> None:
        interaction = SetWayponitRequest(
            uids=uids,
            waypoint=waypoint
        )
        interaction.send(self.rti)

    def initialize(self) -> None:
        self.connect()
        try:
            self.destroy_federation(self.config.federation_name)
            logging.info(f"注销联邦 {self.config.federation_name} 成功")
        except Exception: pass
        try:
            self.create_federation(self.config.federation_name, self.fom_path)
            logging.info(f"创建联邦 {self.config.federation_name} 成功")
        except FederationExecutionAlreadyExists: pass
        self.join_federation(self.config.federation_name)
        logging.info(f"加入联邦 {self.config.federation_name} 成功")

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
        

        UnitData.rti_register_class(self.rti, "*", "*")
        self.bind_discover_instance(UnitData._handle, self.unit_datas.on_discover)
        self.bind_reflect_attributes(UnitData._handle, self.unit_datas.on_reflect)
        SetWayponitRequest.rti_register_class(self.rti, publish=True, subscribe=False)
        self.bind_receive_interaction(SetWayponitRequest._handle, SetWayponitRequest.on_receive)
        
        self.barrier.wait()
        
        self.register_sync_point("InitSync")
        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        # 必须在初始数据同步后开启时间约束, 不能让初始数据同步也带上时间标签否则Monitor接收不到
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()

        self.time_granted = True
        self.time = 0.0
        self.register_sync_point("InitComplete")
        
        logging.info("初始化完成")

    def resign(self):
        super().resign()

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        
        while any(f.process.is_alive() for f in self.federates.values()):
            self.evoke_all_callbacks()
            if self.paused:
                time.sleep(0.1)
                continue
            self.time_advance(self.time + self.config.update_interval)
        for handle, unit_data in self.unit_datas.items():
            logging.info(f"{handle}, {unit_data}")