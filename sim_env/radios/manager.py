import logging
from functools import lru_cache
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Tuple
if TYPE_CHECKING:
    from ..units.base import UnitData
    from ..interactions import RadioEmission, TransmitRequest
    from .base import FrequencyBand
    from .frequency import FrequencyRange
    from .handlers import RadioTransmitterHandler
    from .receiver import RadioReceiver
    from .transmitter import RadioTransmitter

from ..base import *
from ..geos import AsterGDEMQuerier, geod
from .core import *
from .handlers import RadioEmissionHandler


class RadioManager:

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        radio_propagation_speed_mps: float = 299792458.0,
        radio_noise_figure_db: float = 0.0,
        freq_ranges: Iterable["FrequencyRange"] = (),
    ):
        self.querier = querier
        self.radio_propagation_speed_mps = radio_propagation_speed_mps
        self.radio_noise_figure_db = radio_noise_figure_db
        self.active_emissions: RadioEmissionHandler = RadioEmissionHandler(
            freq_ranges=freq_ranges,
        )

    def add_active_emission(self, emission: "RadioEmission") -> None:
        self.active_emissions.append(emission)

    def get_radio_bitrate(self, freq_band: "FrequencyBand", packet: "TransmitRequest") -> float:
        bitrate = freq_band.bandwidth * packet.modulation_type.spectral_efficiency
        if bitrate <= 0:
            raise ValueError("radio bitrate must be positive")
        return bitrate

    def get_transmit_duration(self, packet: "TransmitRequest", freq_band: "FrequencyBand") -> float:
        return len(packet.payload) * 8 / self.get_radio_bitrate(freq_band, packet)
        
    @lru_cache(maxsize=512)
    def get_noise_power(self, freq_band: "FrequencyBand") -> float:
        if freq_band.bandwidth <= 0:
            raise ValueError("noise bandwidth must be positive")
        return -174.0 + 10.0 * np.log10(freq_band.bandwidth) + self.radio_noise_figure_db

    def get_propagation_delay(self, from_pos: Position, to_pos: Position) -> float:
        if self.radio_propagation_speed_mps <= 0:
            raise ValueError("radio_propagation_speed_mps must be positive")
        return from_pos.distance(to_pos) / self.radio_propagation_speed_mps

    def get_interference_transmitters(
        self,
        signal: "RadioEmission",
        unit_datas: Dict[int, "UnitData"],
        radio_transmitters: "RadioTransmitterHandler",
    ) -> List[Tuple["UnitData", "RadioTransmitter", "RadioEmission"]]:
        self.active_emissions.prune_before(signal.start_time)
        transmitters: List[Tuple["UnitData", "RadioTransmitter", "RadioEmission"]] = []
        for emission in self.active_emissions.iter_overlapping(signal):
            if (
                emission.from_uid == signal.from_uid
                and emission.from_txid == signal.from_txid
            ):
                continue
            if emission.end_time <= signal.start_time:
                continue
            unit_data = unit_datas.get(emission.from_uid)
            if unit_data is None:
                continue
            transmitter = radio_transmitters.get_radio(emission.from_txid)
            if transmitter is None:
                continue
            if transmitter.host_uid != emission.from_uid:
                continue
            transmitters.append((unit_data, transmitter, emission))
        return transmitters

    def get_sinr(
        self,
        from_unit: 'UnitData',
        to_unit: 'UnitData',
        transmitter: "RadioTransmitter",
        receiver: "RadioReceiver",
        signal_path_loss_db: Optional[float] = None,
        signal: Optional["RadioEmission"] = None,
        unit_datas: Optional[Dict[int, "UnitData"]] = None,
        radio_transmitters: Optional["RadioTransmitterHandler"] = None,
    ) -> float:
        """计算 SINR"""
        if signal is None or unit_datas is None or radio_transmitters is None:
            raise ValueError("signal, unit_datas and radio_transmitters are required for SINR calculation")
        signal_freq = signal.freq_band.midpoint
        signal_tx_power_dbm = transmitter.get_tx_power(from_unit.pose, to_unit.pose)
        signal_rx_gain_db = receiver.get_rx_gain(from_unit.pose, to_unit.pose)
        if signal_path_loss_db is None:
            signal_path_loss_db = self.get_path_loss(from_unit.pose, to_unit.pose, signal_freq)

        # 获取干扰单元
        interf_transmitters = self.get_interference_transmitters(signal, unit_datas, radio_transmitters)
        interf_tx_powers_dbm, interf_path_losses_db, interf_rx_gains_db, interf_power_factors = [], [], [], []
        for interf_unit, interf_transmitter, interf_emission in interf_transmitters:
            interf_freq = interf_emission.freq_band.midpoint
            overlap_ratio = interf_emission.freq_band.overlap_ratio(signal.freq_band)
            if overlap_ratio <= 0.0:
                continue
            interf_tx_power_dbm = interf_transmitter.get_tx_power(interf_unit.pose, to_unit.pose)
            interf_tx_powers_dbm.append(interf_tx_power_dbm)
            interf_rx_gain_db = receiver.get_rx_gain(interf_unit.pose, to_unit.pose)
            interf_rx_gains_db.append(interf_rx_gain_db)
            interf_path_loss_db = self.get_path_loss(interf_unit.pose, to_unit.pose, interf_freq)
            interf_path_losses_db.append(interf_path_loss_db)
            interf_power_factors.append(overlap_ratio)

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
        
        interf_str = ""
        for (u, interf_transmitter, interf_emission), tx_p, rx_g, pl in zip(
            interf_transmitters,
            interf_tx_powers_dbm,
            interf_rx_gains_db,
            interf_path_losses_db,
        ):
            overlap_ratio = interf_emission.freq_band.overlap_ratio(signal.freq_band)
            interf_str += (
                f"[INTERF {u.name}] "
                f"txid: {interf_transmitter.txid}, "
                f"tx_power: {tx_p:.3f}(dBm), "
                f"rx_gain: {rx_g:.3f}(dB), "
                f"path_loss: {pl:.3f}(dB), "
                f"overlap_ratio: {overlap_ratio:.3f}\n"
            )
        logging.info(
            "[%s->%s]\n%s"
            "[SIGNAL] distance: %.3f(m), tx_power: %.3f(dBm), "
            "rx_gain: %.3f(dB), path_loss: %.3f(dB), sinr: %s",
            from_unit.name,
            to_unit.name,
            interf_str,
            from_unit.pose.distance(to_unit.pose),
            signal_tx_power_dbm,
            signal_rx_gain_db,
            signal_path_loss_db,
            sinr,
        )
        return sinr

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

    # def get_path_loss(
    #     self,
    #     from_unit: 'BaseUnit',
    #     to_unit: 'BaseUnit',
    #     freq: float
    # ) -> float:
    #     record_key = tuple(sorted((from_unit.uid, to_unit.uid)))
    #     if record_key in self.path_loss_records:
    #         record = self.path_loss_records[record_key]
    #         if freq in record.path_losses:
    #             return record.path_losses[freq]
    #         else:
    #             path_loss = self._get_path_loss(
    #                 from_unit.pose, to_unit.pose, freq
    #             )
    #             record.path_losses[freq] = path_loss
    #             return path_loss
    #     path_loss = self._get_path_loss(
    #         from_unit.pose, to_unit.pose, freq
    #     )
    #     if record_key in self.path_loss_records:
    #         del self.path_loss_records[record_key]
    #     self.path_loss_records.add(
    #         record_key,
    #         PathLossRecord(
    #             lifetime=from_unit.team_config.link_update_interval - 1e-9,
    #             from_uid=from_unit.uid,
    #             to_uid=to_unit.uid,
    #             path_losses={freq: path_loss}
    #         )
    #     )
    #     return path_loss
