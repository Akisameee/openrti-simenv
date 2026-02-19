from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,
    RTIambassador,
    FederationExecutionAlreadyExists
)
from pathlib import Path
import logging
from typing import Dict, Optional, Set, Tuple, List


class HLAFederation:
    def __init__(
        self,
        name: str,
        rtinode_address: str,
        fom_path: Path,
        logger: logging.Logger = None
    ):
        self.name = name
        self.rtinode_address = rtinode_address
        self.fom_path = fom_path
        self.logger = logger or logging.getLogger(name)

        self.rti = RTIambassador()

    def initialize(self) -> None:
        self.rti.connect(self, "HLA_EVOKED", self.rtinode_address)
        try:
            self.rti.createFederationExecution("MySimulation", "./demos/MyFOM.xml")
            self.logger.info(f"已创建联邦: {self.name}")
        except FederationExecutionAlreadyExists:
            self.logger.info(f"联邦已存在: {self.name}")