import threading
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Optional, Union, cast

from simpy.events import Event

from .geos import AsterGDEMQuerier
from .interactions import RadioSignal, ReceiveSignal
from .radios import (
    PendingRadioSignal,
    RadioPath,
    RadioPathHandler,
    RadioReceiver,
    RadioReceiverHandler,
    RadioSignalHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
    RadioManager,
)
from .runtime import SimulationFederate
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .schemas import SimulationConfig


class TransmitFederate(SimulationFederate):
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
        self.unit_datas = UnitDataHandler()
        self.radio_transmitters = RadioTransmitterHandler(freq_ranges=config.freq_ranges)
        self.radio_receivers = RadioReceiverHandler(freq_ranges=config.freq_ranges)
        self.radio_paths = RadioPathHandler(freq_ranges=config.freq_ranges)
        self.radio_signals = RadioSignalHandler(freq_ranges=config.freq_ranges)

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

    def manages(self, data: Union[int, UnitData, RadioPath]) -> bool:
        if isinstance(data, int):
            uid = data
        elif isinstance(data, UnitData):
            uid = data.uid
        else:
            uid = data.from_uid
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
        event = self.env.timeout(
            max(0.0, pending_signal.end_time - self.env.now),
            value=pending_signal,
        )
        event.callbacks.append(self._process_radio_signal)

    def _on_radio_signal(
        self,
        signal: RadioSignal,
        timestamp: Optional[float],
    ) -> None:
        if timestamp is None:
            raise ValueError("RadioSignal requires an HLA timestamp")
        self.queue_radio_signal(signal, timestamp)

    def _process_radio_signal(self, event: Event) -> None:
        pending_signal = cast(PendingRadioSignal, event.value)
        signal = pending_signal.signal
        for receiver, receive_time in self.radio_manager.emit(pending_signal):
            target_time = max(receive_time, self.time + self.lookahead)
            self.send(
                ReceiveSignal.model_construct_fast(
                    from_uid=signal.from_uid,
                    from_txid=signal.from_txid,
                    receive_uid=receiver.host_uid,
                    receive_rxid=receiver.id,
                    payload=signal.payload,
                ),
                target_time=target_time,
            )
        self.radio_signals.mark_processed(pending_signal)
        prune_before = self.radio_signals.min_start_time()
        self.radio_signals.prune_before(self.time if prune_before is None else prune_before)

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
        self.bind_receive_interaction(RadioSignal, self._on_radio_signal)
        self.register_interaction(ReceiveSignal, publish=True, subscribe=False)

    def cleanup(self) -> None:
        from .geos.tiles import AsterGDEMTile
        AsterGDEMTile.unlink_owned()
