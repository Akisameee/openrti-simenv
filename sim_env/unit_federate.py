import logging
import threading
from itertools import chain
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Dict, Iterator, Optional, Union

from simpy.events import Event

from .common import ProtocolType
from .interactions import (
    AddWaypoint,
    ArrivedTarget,
    RadioSignal,
    ReceiveSignal,
    SetWaypoint,
)
from .protocols import ReceivedFrame
from .radios import (
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .runtime import SimulationFederate
from .schemas import AddWaypointRequest, SetWaypointRequest
from .units import BaseUnit, UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .schemas import SimulationConfig


logging.basicConfig(
    level=logging.INFO,
    format="[%(processName)s] %(message)s",
    datefmt="%H:%M:%S",
)


class UnitFederate(SimulationFederate):
    advance_mode = "nmr"

    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
        **kwargs,
    ) -> None:
        super().__init__(fid, config, barrier, stop_event, **kwargs)
        self.unit_datas = UnitDataHandler(
            after_add=self.after_unit_add,
            after_remove=self.after_unit_remove,
        )
        self.radio_transmitters = RadioTransmitterHandler(
            after_add=self.after_transmitter_add,
            after_remove=self.after_transmitter_remove,
            freq_ranges=config.freq_ranges,
        )
        self.radio_receivers = RadioReceiverHandler(
            after_add=self.after_receiver_add,
            after_remove=self.after_receiver_remove,
            freq_ranges=config.freq_ranges,
        )
        self.units: Dict[int, BaseUnit] = {}
        self._configured_protocols: dict[int, list[ProtocolType]] = {}
        for radio in chain(config.radio_transmitters, config.radio_receivers):
            protocols = self._configured_protocols.setdefault(radio.host_uid, [])
            if radio.protocol_type not in protocols:
                protocols.append(radio.protocol_type)

    def manages(self, data: Union[int, UnitData]) -> bool:
        uid = data if isinstance(data, int) else data.uid
        return uid % self.config.n_unit_federate == self.fid

    def after_unit_add(self, unit_data: UnitData) -> None:
        if not self.manages(unit_data):
            return
        self.aquire_attr_ownership(
            unit_data,
            set(UnitData.__hla_attr_metas__) - {"pose"},
            "request",
        )
        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit_data.uid] = unit
        for transmitter in self.radio_transmitters.get_host_radios(unit_data.uid):
            unit.protocol_manager.add_transmitter(transmitter)
        for receiver in self.radio_receivers.get_host_radios(unit_data.uid):
            unit.protocol_manager.add_receiver(receiver)
        if self.processes_started:
            self._start_unit_protocols(unit)

    def after_unit_remove(self, unit_data: UnitData) -> None:
        if not self.manages(unit_data):
            return
        unit = self.units.get(unit_data.uid)
        if unit is not None:
            unit.protocol_manager.reset()
        self.units.pop(unit_data.uid, None)

    def after_transmitter_add(self, transmitter: RadioTransmitter) -> None:
        if not self.manages(transmitter.host_uid):
            return
        self.aquire_attr_ownership(
            transmitter,
            {"freq_band", "attitude"},
            "request",
        )
        unit = self.units.get(transmitter.host_uid)
        if unit is not None:
            unit.protocol_manager.add_transmitter(transmitter)

    def after_transmitter_remove(self, transmitter: RadioTransmitter) -> None:
        unit = self.units.get(transmitter.host_uid)
        if unit is not None:
            unit.protocol_manager.remove_transmitter(transmitter)

    def after_receiver_add(self, receiver: RadioReceiver) -> None:
        if not self.manages(receiver.host_uid):
            return
        self.aquire_attr_ownership(
            receiver,
            {"freq_band", "attitude"},
            "request",
        )
        unit = self.units.get(receiver.host_uid)
        if unit is not None:
            unit.protocol_manager.add_receiver(receiver)

    def after_receiver_remove(self, receiver: RadioReceiver) -> None:
        unit = self.units.get(receiver.host_uid)
        if unit is not None:
            unit.protocol_manager.remove_receiver(receiver)

    def add_unit(self, unit_data: UnitData) -> None:
        self.register_instance(unit_data)
        logging.debug("注册实例: %s (%s)", unit_data.name, unit_data._instance_handle)
        unit_data.sync_attrs(self.ambassador, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data
        self.after_unit_add(unit_data)

    def set_waypoint(self, request: SetWaypointRequest) -> None:
        updated_uids = []
        for uid in request.uids:
            unit = self.units.get(uid)
            if unit is None:
                continue
            unit.set_waypoint(request.waypoint)
            updated_uids.append(uid)
        if updated_uids:
            logging.info("设置路径点: %s -> %s", updated_uids, request.waypoint)

    def add_waypoint(self, request: AddWaypointRequest) -> None:
        updated_uids = []
        for uid in request.uids:
            unit = self.units.get(uid)
            if unit is None:
                continue
            unit.add_waypoint(request.waypoint)
            updated_uids.append(uid)
        if updated_uids:
            logging.info("添加路径点: %s -> %s", updated_uids, request.waypoint)

    def emit_radio_signal(self, signal: RadioSignal, start_time: float) -> None:
        self.send(signal, target_time=start_time)

    def _on_set_waypoint(
        self,
        interaction: SetWaypoint,
        timestamp: Optional[float],
    ) -> None:
        self.set_waypoint(SetWaypointRequest(
            uids=interaction.uids,
            waypoint=interaction.waypoint,
        ))

    def _on_add_waypoint(
        self,
        interaction: AddWaypoint,
        timestamp: Optional[float],
    ) -> None:
        self.add_waypoint(AddWaypointRequest(
            uids=interaction.uids,
            waypoint=interaction.waypoint,
        ))

    def _on_arrived_target(
        self,
        interaction: ArrivedTarget,
        timestamp: Optional[float],
    ) -> None:
        unit = self.units.get(interaction.uid)
        if unit is None:
            return
        unit.on_arrived_target()
        logging.info("节点到达目标: %s", interaction.uid)

    def _on_receive_signal(
        self,
        interaction: ReceiveSignal,
        timestamp: Optional[float],
    ) -> None:
        if timestamp is None:
            raise ValueError("ReceiveSignal requires an HLA timestamp")
        unit = self.units.get(interaction.receive_uid)
        if unit is None:
            return
        manager = unit.protocol_manager
        frame = ReceivedFrame(
            receive_time=timestamp,
            from_uid=interaction.from_uid,
            from_txid=interaction.from_txid,
            receive_uid=interaction.receive_uid,
            receive_rxid=interaction.receive_rxid,
            payload=interaction.payload,
        )
        uid = unit.data.uid

        def deliver(_event: Event) -> None:
            if self.units.get(uid) is unit and unit.data.alive:
                manager.receive(frame)

        self.env.timeout(max(0.0, timestamp - self.env.now)).callbacks.append(deliver)

    def _rti_register(self) -> None:
        self.register_class(UnitData, "*", "*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(RadioTransmitter, "*", "*")
        self.bind_discover_instance(RadioTransmitter, self.radio_transmitters.on_discover)
        self.bind_remove_instance(RadioTransmitter, self.radio_transmitters.on_remove)
        self.bind_reflect_attributes(RadioTransmitter, self.radio_transmitters.on_reflect)
        self.register_class(RadioReceiver, "*", "*")
        self.bind_discover_instance(RadioReceiver, self.radio_receivers.on_discover)
        self.bind_remove_instance(RadioReceiver, self.radio_receivers.on_remove)
        self.bind_reflect_attributes(RadioReceiver, self.radio_receivers.on_reflect)

        self.register_interaction(SetWaypoint, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWaypoint, self._on_set_waypoint)
        self.register_interaction(AddWaypoint, publish=False, subscribe=True)
        self.bind_receive_interaction(AddWaypoint, self._on_add_waypoint)
        self.register_interaction(ArrivedTarget, publish=False, subscribe=True)
        self.bind_receive_interaction(ArrivedTarget, self._on_arrived_target)
        self.register_interaction(RadioSignal, publish=True, subscribe=False)
        self.register_interaction(ReceiveSignal, publish=False, subscribe=True)
        self.bind_receive_interaction(ReceiveSignal, self._on_receive_signal)

    def start_processes(self) -> None:
        for unit in self.units.values():
            self._start_unit_protocols(unit)
        self.env.process(self._unit_loop())

    def _start_unit_protocols(self, unit: BaseUnit) -> None:
        manager = unit.protocol_manager
        manager.configure_components(self._configured_protocols.get(unit.data.uid, ()))
        for component in manager.components.values():
            component.start()

    def _unit_loop(self) -> Iterator[Event]:
        while not self.terminated:
            for unit in self.units.values():
                unit.update()
            yield self.env.timeout(self.config.update_interval)
