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
                    self.uid_map._set(instance)
                    federate.unit_shapes[instance.uid] = UnitShape(federate, instance)
                    logging.debug(f"已创建节点实例与图形: {instance.uid}")
                else:
                    logging.error(f"无效的节点实例: {instance}")
            else:
                self[handle].decode(attr_values)

    def on_remove(
        self,
        federate: "PygameVisualizer",
        handle: ObjectInstanceHandle
    ) -> UnitData:
        instance = super().on_remove(federate, handle)
        if instance is not None:
            federate.unit_shapes.pop(instance.uid, None)
        return instance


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
                    self.lid_map._set(instance)
                    federate.link_shapes[instance.lid] = LinkShape(federate, instance)
                    logging.debug(f"已创建链路实例与图形: {instance.lid}")
                else:
                    logging.error(f"无效的链路实例: {instance}")
            else:
                self[handle].decode(attr_values)

    def on_remove(
        self,
        federate: "PygameVisualizer",
        handle: ObjectInstanceHandle
    ) -> LinkData:
        instance = super().on_remove(federate, handle)
        if instance is not None:
            federate.link_shapes.pop(instance.lid, None)
        return instance

