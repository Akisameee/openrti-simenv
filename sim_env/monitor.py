from rti1516e import (
    FederateHandle
)
import multiprocessing
from typing import Dict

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
        
        self.unit_federates: Dict[FederateHandle, UnitFederate] = {}
        self.link_federates: Dict[FederateHandle, LinkFederate] = {}

    def _run_unit_federate(
        self,
        name: str,
        team: Team
    ) -> multiprocessing.Process:
        def run() -> None:
            unit_federate = UnitFederate(
                config=self.config,
                name=name,
                team=team
            )
            unit_federate.run()
        process = multiprocessing.Process(target=run)
        process.start()
        return process
    
    def _run_link_federate(
        self,
        name: str,
        team: Team
    ) -> multiprocessing.Process:
        def run() -> None:
            link_federate = LinkFederate(
                config=self.config,
                name=name,
                team=team
            )
            link_federate.run()
        process = multiprocessing.Process(target=run)
        process.start()
        return process

    def initialize(self) -> None:
        for team, team_config in self.config.team_configs.items():
            for idx in range(team_config.n_unit_federate):
                self._run_unit_federate(
                    name=f"{self.name}_UnitFederate_{team.name}_{idx}",
                    team=team
                )
            for idx in range(team_config.n_link_federate):
                self._run_link_federate(
                    name=f"{self.name}_LinkFederate_{team.name}_{idx}",
                    team=team
                )