import logging
import multiprocessing
import threading
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Optional, Union

from rti1516e import FederateHandle, InvalidLogicalTime

from hla import HLAFederate

from .geos import AsterGDEMQuerier
from .interactions import RadioSignal, ReceiveSignal
from .radios import (
    RadioPath,
    RadioPathHandler,
    RadioManager,
    PendingRadioSignal,
    PendingRadioSignalHandler,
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

        self.unit_datas = UnitDataHandler()
        self.radio_transmitters = RadioTransmitterHandler(freq_ranges=config.freq_ranges)
        self.radio_receivers = RadioReceiverHandler(freq_ranges=config.freq_ranges)
        self.radio_paths = RadioPathHandler(freq_ranges=config.freq_ranges)
        self.radio_signals = PendingRadioSignalHandler(freq_ranges=config.freq_ranges)

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(
            self.querier,
            config,
            unit_datas=self.unit_datas.uid_map,
            radio_transmitters=self.radio_transmitters,
            radio_receivers=self.radio_receivers,
            radio_paths=self.radio_paths,
            radio_signals=self.radio_signals,
        )

        self.barrier = barrier
        self.terminated = False
        self.stop_event = stop_event

    def manages(self, data: Union[int, UnitData, RadioPath]) -> bool:
        if isinstance(data, int): uid = data
        elif isinstance(data, UnitData): uid = data.uid
        else: uid = data.from_uid
        return uid % self.config.n_transmit_federate == self.fid

    def queue_radio_signal(self, signal: RadioSignal, start_time: float) -> None:
        rx_candidates = (
            self.radio_manager.get_rx_candidates(signal)
            if self.manages(signal.from_uid) else ()
        )
        pending_signal = PendingRadioSignal(
            signal=signal,
            start_time=start_time,
            end_time=start_time + signal.duration,
            rx_candidates=tuple(rx_candidates),
        )
        self.radio_signals.append(pending_signal)

    def _process_ready_radio_signals(self) -> None:
        ready_signals = self.radio_signals.pop_ready(self.time)
        for pending_signal in ready_signals:
            signal = pending_signal.signal
            for receiver, receive_time in self.radio_manager.emit(pending_signal):
                receive_signal = ReceiveSignal.model_construct_fast(
                    time=receive_time,
                    from_uid=signal.from_uid,
                    receive_uid=receiver.host_uid,
                    payload=signal.payload,
                )
                target_time = max(receive_time, self.time + self.lookahead)
                self.send(receive_signal, target_time=target_time)
        prune_before = self.radio_signals.min_start_time
        if prune_before is None:
            prune_before = self.time
        self.radio_signals.prune_before(prune_before)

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

        self.register_interaction(RadioSignal, publish=False, subscribe=True)
        self.bind_receive_interaction(RadioSignal, RadioSignal.on_receive)
        self.register_interaction(ReceiveSignal, publish=True, subscribe=False)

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

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated and not self.should_stop:
            self.evoke_all_callbacks()
            self._process_ready_radio_signals()
            target_time = min(
                self.time + self.config.update_interval,
                self.radio_signals.next_signal_end_time or float("inf"),
            )
            if target_time > self.config.max_run_time:
                break

            self.next_message_advance(target_time)
            if self.should_stop:
                break
            self._process_ready_radio_signals()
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

    def cleanup(self) -> None:
        from .geos.tiles import AsterGDEMTile
        AsterGDEMTile.unlink_owned()
