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
from sim_env.links import *
from .unit_shape import UnitShape
from .link_shape import LinkShape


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


class VisualizerLinkDataHandler(LinkDataHandler):
    def on_reflect(
        self,
        federate: "PygameVisualizer",
        handle: ObjectInstanceHandle,
        attr_values: Dict[AttributeHandle, bytes]
    ) -> None:
        if handle in self:
            if self[handle] is None:
                instance = LinkData.from_attrs(attr_values, handle)
                self[handle] = instance
                if hasattr(instance, "lid"):
                    self._lid_map[instance.lid] = self[handle]
                    federate.link_shapes.append(LinkShape(federate, instance))
                    logging.info(f"已创建链路实例与图形: {instance.lid}")
                else:
                    logging.error(f"无效的链路实例: {instance}")
            else:
                self[handle].decode(attr_values)
