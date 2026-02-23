from rti1516e import (
    FederateHandle,

    FederationExecutionAlreadyExists
)
import threading
import multiprocessing
from typing import Dict, List

from .base import Team
from .hla import HLAFederate
from .configs import SimulationConfig
from .units import UnitFederate
from .links import LinkFederate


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
        self.fom_path = fom_path
        
        self.unit_federates: Dict[FederateHandle, multiprocessing.Process] = {}
        self.link_federates: Dict[FederateHandle, multiprocessing.Process] = {}
        self.federate_processes: List[multiprocessing.Process] = []

    def initialize(self) -> None:
        self.connect()
        try: self.create_federation(self.config.federation_name, self.fom_path)
        except FederationExecutionAlreadyExists: pass
        self.join_federation(self.config.federation_name)

        barrier = multiprocessing.Barrier(self.n_process)
        for team, team_config in self.config.team_configs.items():
            for idx in range(team_config.n_unit_federate):
                federate_name = f"{self.name}_UnitFederate_{team.name}_{idx}"
                process = UnitFederate.run(
                    config=self.config,
                    name=federate_name,
                    team=team,
                    barrier=barrier
                )
                self.federate_processes.append(process)
            for idx in range(team_config.n_link_federate):
                pass

    def _run(self) -> None:
        self.initialize()
        for process in self.federate_processes:
            process.start()
        for process in self.federate_processes:
            process.join()