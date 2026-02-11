from typing import Dict, Optional, Set, Tuple, List
from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
)

class HLAObject:
    def __init__(
        self,
        object_instance_handle: ObjectInstanceHandle,
        object_class_handle: ObjectClassHandle,
        attribute_handles: Set[AttributeHandle],
        owning_federate: Optional[FederateHandle] = None
    ):
        self.object_instance_handle = object_instance_handle
        self.object_class_handle = object_class_handle
        self.attribute_handles = attribute_handles
        self.owning_federate = owning_federate