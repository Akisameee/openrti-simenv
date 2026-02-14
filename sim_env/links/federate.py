from ..hla import HLAFederateAmbassador

class LinkFederate(HLAFederateAmbassador):
    def __init__(self, name: str, rtinode_address: str):
        super().__init__(name, rtinode_address)