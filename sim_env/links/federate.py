import logging
from rti1516e import (
    FederateHandle
)
import threading
from typing import Optional


from ..configs import SimulationConfig
from ..base import Team
from ..hla import HLAFederate

class LinkFederate(HLAFederate):
    def __init__(
        self,
        config: SimulationConfig,
        name: str,
        team: Team,
        barrier: Optional[threading.Barrier]
    ) -> None:
        self.config = config
        super().__init__(
            name = name,
            rtinode_address = self.config.rtinode_address,
            logger = logging.getLogger(name)
        )
        self.team = team
        self.team_config = self.config.team_configs[self.team]

        self.barrier = barrier
        self.initialized = False
        
    def initialize(self) -> FederateHandle:
        if self.initialized:
            return self.handle
        self.connect()
        if self.barrier:
            self.barrier.wait()
        self.handle = self.join_federation(self.config.federation_name)
        self.sync("ReadyToRun")
        self.initialized = True
        return self.handle

    def run(self) -> None:
        if not self.initialized:
            self.initialize()
        
        target_time = self.time + self.config.update_interval
        self.time_advance(target_time)