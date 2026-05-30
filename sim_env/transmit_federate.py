import logging
import multiprocessing
import threading
from collections import deque
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Deque, Optional, Union

from rti1516e import FederateHandle, InvalidLogicalTime

from hla import HLAFederate

from .geos import AsterGDEMQuerier
from .interactions import RadioEmission, ReceiveTransmitRequest
from .radios import (
    RadioPath,
    RadioPathHandler,
    RadioManager,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .configs import SimulationConfig


class TransmitFederate(HLAFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
        *args,
        **kwargs
    ) -> None:
        self.fid = fid
        self.config = config
        super().__init__(
            name=f"{config.federation_name}_TransmitFederate_{fid}",
            rtinode_address=config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler(
            freq_ranges=config.freq_ranges,
        )
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler(
            freq_ranges=config.freq_ranges,
        )
        self.radio_paths: RadioPathHandler = RadioPathHandler(freq_ranges=config.freq_ranges)
        self.pending_radio_emissions: Deque[RadioEmission] = deque()

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(
            self.querier,
            config,
            unit_datas=self.unit_datas.uid_map,
            radio_transmitters=self.radio_transmitters,
            radio_receivers=self.radio_receivers,
            radio_paths=self.radio_paths,
        )

        self.barrier = barrier
        self.terminated = False
        self.stop_event = stop_event

    def manages(self, data: Union[int, UnitData, RadioPath]) -> bool:
        if isinstance(data, int): uid = data
        elif isinstance(data, UnitData): uid = data.uid
        else: uid = data.from_uid
        return uid % self.config.n_transmit_federate == self.fid

    def queue_radio_emission(self, emission: RadioEmission) -> None:
        self.radio_manager.add_active_emission(emission)
        if not self.manages(emission.from_uid):
            return
        self.pending_radio_emissions.append(emission)

    def _process_pending_radio_emissions(self) -> None:
        while self.pending_radio_emissions:
            emission = self.pending_radio_emissions.popleft()
            for receive_request in self.radio_manager.emit(emission):
                try:
                    self.send(
                        receive_request,
                        target_time=max(
                            self.time + self.lookahead,
                            receive_request.time,
                        )
                    )
                except InvalidLogicalTime as e:
                    logging.error("%s", e)

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(RadioTransmitter, publish=None, subscribe="*")
        self.bind_discover_instance(RadioTransmitter, self.radio_transmitters.on_discover)
        self.bind_remove_instance(RadioTransmitter, self.radio_transmitters.on_remove)
        self.bind_reflect_attributes(RadioTransmitter, self.radio_transmitters.on_reflect)
        self.register_class(RadioReceiver, publish=None, subscribe="*")
        self.bind_discover_instance(RadioReceiver, self.radio_receivers.on_discover)
        self.bind_remove_instance(RadioReceiver, self.radio_receivers.on_remove)
        self.bind_reflect_attributes(RadioReceiver, self.radio_receivers.on_reflect)

        self.register_class(RadioPath, publish=None, subscribe="*")
        self.bind_discover_instance(RadioPath, self.radio_paths.on_discover)
        self.bind_remove_instance(RadioPath, self.radio_paths.on_remove)
        self.bind_reflect_attributes(RadioPath, self.radio_paths.on_reflect)

        self.register_interaction(RadioEmission, publish=False, subscribe=True)
        self.bind_receive_interaction(RadioEmission, RadioEmission.on_receive)
        self.register_interaction(ReceiveTransmitRequest, publish=True, subscribe=False)

    def initialize(self) -> None:
        self.connect()
        logging.info("已连接")
        self.handle = self.join_federation(self.config.federation_name)
        logging.info("已加入联邦: %s", self.config.federation_name)

        self._rti_register()
        if self.barrier:
            self.barrier.wait()

        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info("初始化完成")

    def cleanup(self) -> None:
        from .geos.tiles import AsterGDEMTile
        AsterGDEMTile.unlink_owned()

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated and not self.should_stop:
            self.evoke_all_callbacks()
            self._process_pending_radio_emissions()
            target_time = self.time + self.config.update_interval
            if target_time > self.config.max_run_time:
                break

            self.next_message_advance(target_time)
            if self.should_stop:
                break
            self._process_pending_radio_emissions()
            logging.debug("已推进到 %.4fs", self.time)

    @classmethod
    def run(
        cls,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
    ) -> multiprocessing.Process:
        return super().run(
            fid=fid,
            config=config,
            barrier=barrier,
            stop_event=stop_event,
            name=f"{config.federation_name}_TransmitFederate_{fid}",
        )
