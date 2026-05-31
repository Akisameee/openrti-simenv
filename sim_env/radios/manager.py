import logging
import random
from functools import lru_cache
from typing import TYPE_CHECKING, Dict, Iterator, List, Optional, Tuple
if TYPE_CHECKING:
    from ..configs import SimulationConfig
    from ..units.base import UnitData
    from ..interactions import RadioSignal
    from .base import FrequencyBand, ModulationType
    from .devices import RadioReceiver, RadioReceiverHandler, RadioTransmitter, RadioTransmitterHandler
    from .path import RadioPath, RadioPathHandler

from ..base import *
from ..geos import AsterGDEMQuerier, geod
from .core import *
from .handlers import PendingRadioSignal, RadioSignalHandler


class RadioManager:

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        config: "SimulationConfig",
        unit_datas: Optional[Dict[int, "UnitData"]] = None,
        radio_transmitters: Optional["RadioTransmitterHandler"] = None,
        radio_receivers: Optional["RadioReceiverHandler"] = None,
        radio_paths: Optional["RadioPathHandler"] = None,
        radio_signals: Optional[RadioSignalHandler] = None,
    ):
        self.querier = querier
        self.config = config
        self.radio_propagation_speed_mps = config.radio_propagation_speed_mps
        self.radio_noise_figure_db = config.radio_noise_figure_db
        self.radio_signals = (
            radio_signals
            if radio_signals is not None
            else RadioSignalHandler(freq_ranges=config.freq_ranges)
        )
        self.unit_datas = unit_datas
        self.radio_transmitters = radio_transmitters
        self.radio_receivers = radio_receivers
        self.radio_paths = radio_paths

    @lru_cache(maxsize=512)
    def get_noise_power(self, freq_band: "FrequencyBand") -> float:
        if freq_band.bandwidth <= 0:
            raise ValueError("noise bandwidth must be positive")
        return -174.0 + 10.0 * np.log10(freq_band.bandwidth) + self.radio_noise_figure_db

    def get_propagation_delay(self, from_pos: Position, to_pos: Position) -> float:
        if self.radio_propagation_speed_mps <= 0:
            raise ValueError("radio_propagation_speed_mps must be positive")
        return from_pos.distance(to_pos) / self.radio_propagation_speed_mps

    def iter_interference_paths(
        self,
        to_unit: "UnitData",
        receiver: "RadioReceiver",
        pending: PendingRadioSignal,
    ) -> Iterator[Tuple["UnitData", "RadioTransmitter", PendingRadioSignal, "RadioPath"]]:
        signal = pending.signal
        for interf_pending in self.radio_signals.iter_overlapping(pending):
            interf_signal = interf_pending.signal
            if (
                interf_signal.from_uid == signal.from_uid
                and interf_signal.from_txid == signal.from_txid
            ):
                continue
            unit_data = self.unit_datas.get(interf_signal.from_uid)
            if unit_data is None:
                continue
            transmitter = self.radio_transmitters.get_radio(interf_signal.from_txid)
            if transmitter is None:
                continue
            if transmitter.host_uid != interf_signal.from_uid:
                continue
            path = self.radio_paths.find_rx_path(
                unit_data.uid,
                to_unit.uid,
                receiver.id,
                interf_signal.freq_band,
            )
            if path is None or path.path_loss is None:
                continue
            yield unit_data, transmitter, interf_pending, path

    def get_sinr(
        self,
        from_unit: 'UnitData',
        to_unit: 'UnitData',
        tx: "RadioTransmitter",
        rx: "RadioReceiver",
        signal_pending: PendingRadioSignal,
    ) -> float:
        """计算 SINR"""
        signal = signal_pending.signal
        signal_link = self.radio_paths.find_rx_path(
            from_unit.uid, to_unit.uid,
            rx.id, signal.freq_band,
        )
        if signal_link is None or signal_link.path_loss is None:
            return float("-inf")
        signal_path_loss_db = signal_link.path_loss
        signal_tx_power_dbm = tx.get_tx_power(from_unit.pose, to_unit.pose)
        signal_rx_gain_db = rx.get_rx_gain(from_unit.pose, to_unit.pose)

        # 获取干扰传播路径
        interf_tx_powers_dbm, interf_path_losses_db, interf_rx_gains_db, interf_power_factors = [], [], [], []
        for interf_unit, interf_tx, interf_pending, interf_path in self.iter_interference_paths(
            to_unit, rx, signal_pending,
        ):
            interf_signal = interf_pending.signal
            freq_overlap_ratio = interf_signal.freq_band.overlap_ratio(signal.freq_band)
            if freq_overlap_ratio <= 0.0:
                continue
            time_overlap_ratio = signal_pending.time_overlap_ratio(interf_pending)
            if time_overlap_ratio <= 0.0:
                continue
            interf_tx_power_dbm = interf_tx.get_tx_power(interf_unit.pose, to_unit.pose)
            interf_rx_gain_db = rx.get_rx_gain(interf_unit.pose, to_unit.pose)
            interf_path_loss_db = interf_path.path_loss
            interf_tx_powers_dbm.append(interf_tx_power_dbm)
            interf_rx_gains_db.append(interf_rx_gain_db)
            interf_path_losses_db.append(interf_path_loss_db)
            interf_power_factors.append(freq_overlap_ratio * time_overlap_ratio)

        sinr = calculate_sinr_ratio(
            signal_tx_power_dbm=signal_tx_power_dbm,
            signal_rx_gain_db=signal_rx_gain_db,
            signal_path_loss_db=signal_path_loss_db,
            noise_power_dbm=self.get_noise_power(signal.freq_band),
            interf_tx_powers_dbm=np.array(interf_tx_powers_dbm),
            interf_rx_gains_db=np.array(interf_rx_gains_db),
            interf_path_losses_db=np.array(interf_path_losses_db),
            interf_power_factors=np.array(interf_power_factors),
        )
        
        # interf_str = ""
        # for (u, interf_tx, interf_signal), tx_p, rx_g, pl in zip(
        #     used_interf_transmitters,
        #     interf_tx_powers_dbm,
        #     interf_rx_gains_db,
        #     interf_path_losses_db,
        # ):
        #     overlap_ratio = interf_signal.freq_band.overlap_ratio(signal.freq_band)
        #     interf_str += (
        #         f"[INTERF {u.name}] "
        #         f"txid: {interf_transmitter.id}, "
        #         f"tx_power: {tx_p:.3f}(dBm), "
        #         f"rx_gain: {rx_g:.3f}(dB), "
        #         f"path_loss: {pl:.3f}(dB), "
        #         f"overlap_ratio: {overlap_ratio:.3f}\n"
        #     )
        # logging.info(
        #     "[%s->%s]\n%s"
        #     "[SIGNAL] distance: %.3f(m), tx_power: %.3f(dBm), "
        #     "rx_gain: %.3f(dB), path_loss: %.3f(dB), sinr: %s",
        #     from_unit.name,
        #     to_unit.name,
        #     interf_str,
        #     from_unit.pose.distance(to_unit.pose),
        #     signal_tx_power_dbm,
        #     signal_rx_gain_db,
        #     signal_path_loss_db,
        #     sinr,
        # )
        return sinr

    def get_ber(self, modulation_type: "ModulationType", sinr: float) -> float:
        return calculate_ber(
            sinr,
            int(modulation_type.value),
            modulation_type.spectral_efficiency,
        )

    def check_lost(
        self,
        modulation_type: "ModulationType",
        sinr: float,
        n_bits: int,
        max_bit_errors: int = 0,
    ) -> bool:
        success_probability = calculate_success_probability(
            sinr,
            int(modulation_type.value),
            modulation_type.spectral_efficiency,
            n_bits,
            max_bit_errors,
        )
        return random.random() > success_probability

    def get_rx_candidates(
        self,
        signal: "RadioSignal",
    ) -> List["RadioReceiver"]:
        if (
            self.unit_datas is None
            or self.radio_transmitters is None
            or self.radio_receivers is None
            or self.radio_paths is None
        ):
            raise ValueError("RadioManager state is not bound")

        from_unit = self.unit_datas.get(signal.from_uid)
        transmitter = self.radio_transmitters.get_radio(signal.from_txid)
        if from_unit is None or transmitter is None:
            return []
        if transmitter.host_uid != signal.from_uid:
            raise ValueError(
                f"transmitter {signal.from_txid} does not belong to unit {signal.from_uid}"
            )

        rx_candidates: List["RadioReceiver"] = []
        seen_rxids: set[int] = set()
        for radio_path in self.radio_paths.get_rx_paths(signal.from_uid, signal.freq_band):
            if radio_path.from_uid == signal.from_uid:
                receive_uid = radio_path.to_uid
                rxid = getattr(radio_path, "to_rxid", None)
            elif radio_path.to_uid == signal.from_uid:
                receive_uid = radio_path.from_uid
                rxid = getattr(radio_path, "from_rxid", None)
            else:
                continue
            if rxid is None or rxid in seen_rxids:
                continue

            to_unit = self.unit_datas.get(receive_uid)
            receiver = self.radio_receivers.get_radio(rxid)
            if to_unit is None or receiver is None:
                continue
            if receiver.host_uid != receive_uid:
                raise ValueError(f"receiver {rxid} does not belong to unit {receive_uid}")
            if not receiver.freq_band.contains(signal.freq_band):
                continue

            rx_candidates.append(receiver)
            seen_rxids.add(rxid)
        return rx_candidates

    def emit(
        self,
        pending: PendingRadioSignal,
    ) -> List[Tuple["RadioReceiver", float]]:
        if (
            self.unit_datas is None
            or self.radio_transmitters is None
            or self.radio_receivers is None
            or self.radio_paths is None
        ):
            raise ValueError("RadioManager state is not bound")

        signal = pending.signal
        from_unit = self.unit_datas.get(signal.from_uid)
        transmitter = self.radio_transmitters.get_radio(signal.from_txid)
        if from_unit is None or transmitter is None:
            return []
        if transmitter.host_uid != signal.from_uid:
            raise ValueError(
                f"transmitter {signal.from_txid} does not belong to unit {signal.from_uid}"
            )

        receive_results: List[Tuple["RadioReceiver", float]] = []
        for receiver in pending.rx_candidates:
            to_unit = self.unit_datas.get(receiver.host_uid)
            if to_unit is None:
                continue
            sinr = self.get_sinr(
                from_unit,
                to_unit,
                transmitter,
                receiver,
                pending,
            )
            if self.check_lost(signal.modulation_type, sinr, len(signal.payload) * 8):
                continue

            receive_time = pending.end_time + self.get_propagation_delay(
                from_unit.pose,
                to_unit.pose,
            )
            receive_results.append((receiver, receive_time))
        return receive_results

    def sample_points(
        self,
        from_pos: Position,
        to_pos: Position,
        num_points: int = 11
    ) -> Tuple[List[Tuple[float, float]], float]:
        """经纬度等距插值"""
        if num_points and num_points <= 10:
            raise ValueError("num_points 必须大于10")
        az12, az21, total_distance = geod.inv(
            from_pos.lon, from_pos.lat,
            to_pos.lon, to_pos.lat,
        )
        distances = [i * (total_distance / (num_points - 1)) for i in range(num_points)]
        points = []
        for dist in distances:
            lon, lat, _ = geod.fwd(from_pos.lon, from_pos.lat, az12, dist)
            points.append((lon, lat))
        return points, total_distance

    def get_path_loss(
        self,
        from_pos: Position,
        to_pos: Position,
        freq: float = 0.023, # Frequency(Ghz)
        Tpc: float = 95, # Percentage of average year for which the predicted basic transmission loss is not exceeded(%)
        zone_code: int = 1, # Zone code at distance di from transmitter (1 = Sea, 3 = Coastal Land, 4 = Inland)
        to_antenna_gain: float = 0,  # Receiver antenna gain (dBi)
        from_antenna_gain: float = 0,  # Transmitter antenna gain (dBi)
        FlagVP: int = 1, # Polarisation: 1 = vertical; 0 = horizontal
    ) -> float:
        points, distance = self.sample_points(from_pos, to_pos)
        if distance < 1.0:
            return 0.0
        GHz = freq / 1e9
        if GHz <= 0.0:
            return 0.0
        # 如果两者距离小于1km,使用自由空间路径损耗
        if distance < 1000 or distance < abs(from_pos.alt - to_pos.alt):
            return tl_free_space(GHz, distance / 1000)
        distances = np.linspace(0, distance / 1000 , len(points))
        elevations = np.array(self.querier.query_batch(points))
        zone_codes = np.full(len(points), zone_code)
        try:
            path_loss = bt_loss(
                distances, elevations, zone_codes, GHz, Tpc,
                to_pos.lon, to_pos.lat, from_pos.lon, from_pos.lat,
                max(1.0, to_pos.alt - float(elevations[-1])),
                max(1.0, from_pos.alt - float(elevations[0])),
                to_antenna_gain, from_antenna_gain, FlagVP
            )
        except Exception:
            logging.exception("bt_loss error")
            path_loss = tl_free_space(GHz, distance / 1000)
        return max(0.0, path_loss)
