import logging
import threading
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Dict, Iterator, Optional

from rti1516e import AttributeHandle
from simpy.events import Event

from .geos import AsterGDEMQuerier
from .interactions import ArrivedTarget
from .mobility import MobilityManager
from .runtime import SimulationFederate
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .schemas import SimulationConfig


logging.basicConfig(
    level=logging.INFO,
    format="[%(processName)s] %(message)s",
    datefmt="%H:%M:%S",
)


class MobilityFederate(SimulationFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
        **kwargs,
    ) -> None:
        super().__init__(fid, config, barrier, stop_event, **kwargs)
        self.querier = AsterGDEMQuerier()
        self.unit_datas = UnitDataHandler(
            after_add=self.after_reflect_init,
            after_reflect=self.after_reflect,
        )
        self.mobility_manager = MobilityManager(self.querier)

    def manages(self, unit_data: UnitData) -> bool:
        return unit_data.uid % self.config.n_mobility_federate == self.fid

    def after_reflect_init(self, unit_data: UnitData) -> None:
        if self.manages(unit_data):
            self.aquire_attr_ownership(unit_data, "pose", "request")
            self.mobility_manager.add(unit_data)

    def after_reflect(
        self,
        unit_data: UnitData,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if self.manages(unit_data) and unit_data._attrs_to_handles["target"] in attr_values:
            self.mobility_manager.update_unit(unit_data)

    def _rti_register(self) -> None:
        self.register_class(UnitData, "pose", {"uid", "target", "pose", "state"})
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)
        self.register_interaction(ArrivedTarget, publish=True, subscribe=False)

    def after_time_management_enabled(self) -> None:
        for unit_data in self.unit_datas.values():
            if unit_data is not None:
                self.wait_for_ownership(unit_data, "pose")

    def _update_mobility(self) -> None:
        self.mobility_manager.update(self.config.update_interval)
        for unit_data in self.unit_datas.values():
            if unit_data is not None:
                unit_data.sync_attrs(self.ambassador, "pose")

        for index, route in enumerate(self.mobility_manager.routes):
            if route.update():
                self.send(ArrivedTarget.model_construct_fast(
                    uid=self.mobility_manager.unit_datas[index].uid,
                ))

    def _mobility_loop(self) -> Iterator[Event]:
        while True:
            self._update_mobility()
            yield self.env.timeout(self.config.update_interval)

    def start_processes(self) -> None:
        self.env.process(self._mobility_loop())

    def cleanup(self) -> None:
        from .geos.tiles import AsterGDEMTile
        AsterGDEMTile.unlink_owned()
