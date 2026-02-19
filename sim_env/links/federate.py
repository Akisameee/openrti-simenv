import logging
from rti1516e import (
    FederateHandle
)
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from ..monitor import SimulationFederation

from ..configs import SimulationConfig
from ..base import Team
from ..hla import HLAFederate

class LinkFederate(HLAFederate):
    def __init__(
        self,
        config: SimulationConfig,
        name: str,
        team: Team
    ) -> None:
        self.config = config
        super().__init__(
            name = name,
            rtinode_address = self.config.rtinode_address,
            logger = logging.getLogger(name)
        )
        self.team = team
        self.team_config = self.config.team_configs[self.team]
        self.initialized: bool = False
        
    def initialize(self) -> FederateHandle:
        if self.initialized:
            return self.handle
        self.connect()
        self.handle = self.join(self.config.federation_name)
        self.sync("ReadyToRun")
        self.initialized = True
        return self.handle

    def run(self) -> None:
        if not self.initialized:
            self.initialize()
        
        target_time = self.time + self.config.update_interval
        self.time_advance(target_time)