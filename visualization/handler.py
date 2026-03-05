from rti1516e import (
    ObjectInstanceHandle,
    AttributeHandle,

)
import logging
from typing import TYPE_CHECKING, Dict, Optional, Tuple, List
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from hla import HLAFederate
from sim_env.units import *
from visualization.unit_shape import UnitShape


class VisualizerUnitDataHandler(UnitDataHandler):
    def on_reflect(
        self,
        federate: "PygameVisualizer",
        handle: ObjectInstanceHandle,
        attr_values: Dict[AttributeHandle, bytes]
    ) -> None:
        if handle in self:
            if self[handle] is None:
                instance = UnitData.from_attrs(attr_values, handle)
                self[handle] = instance
                if hasattr(instance, "uid"):
                    self._uid_map[instance.uid] = self[handle]
                    federate.unit_shapes.append(UnitShape(federate, instance))
                    logging.info(f"已创建节点实例与图形: {instance.uid}")
                else:
                    logging.error(f"无效的节点实例: {instance}")
            else:
                self[handle].decode(attr_values)