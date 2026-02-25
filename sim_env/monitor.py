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
from .units import UnitFederate, UnitData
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
        
        self.unit_federates: Dict[FederateHandle, multiprocessing.Process] = {}
        self.link_federates: Dict[FederateHandle, multiprocessing.Process] = {}
        self.federates: Dict[str, HLAFederateInstance] = {}

        self.unit_datas: Dict[ObjectInstanceHandle, Optional[UnitData]] = {}

    def announceSynchronizationPoint(self, label: str, tag: Any):
        self.rti.synchronizationPointAchieved(label)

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
        else:
            logging.warning(f"未知的实例: {theObject}")

    def initialize(self) -> None:
        self.connect()
        try:
            self.create_federation(self.config.federation_name, self.fom_path)
            logging.info(f"创建联邦 {self.config.federation_name} 成功")
        except FederationExecutionAlreadyExists: pass
        self.join_federation(self.config.federation_name)
        logging.info(f"加入联邦 {self.config.federation_name} 成功")

        UnitData.rti_register_class(self.rti, "*", "*")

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

    def _run(self) -> None:
        self.initialize()
        self.barrier.wait()
        self.rti.evokeCallback(0.1)
        self.register_sync_point("ReadyToRun")

        while any(f.process.is_alive() for f in self.federates.values()):
            self.rti.evokeCallback(0.1)
        for handle, unit_data in self.unit_datas.items():
            logging.info(f"{handle}, {unit_data}")