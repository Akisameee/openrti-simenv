
from typing import Dict, List

from ..hla import HLAFederateAmbassador
from .base import UnitData
from ..configs import SimulationConfig
from ..base import Team

class UnitFederate(HLAFederateAmbassador):
    def __init__(
        self,
        config: SimulationConfig,
        name: str,
        team: Team
    ) -> None:
        super().__init__(name, config.rtinode_address)
        self.config = config
        self.team = team
        self.team_config = config.team_configs[self.team]

        self.unit_datas: Dict[int, UnitData] = {}