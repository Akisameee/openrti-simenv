import logging
from pathlib import Path
from pyproj import Geod
from typing import TYPE_CHECKING, Dict, List, Optional
if TYPE_CHECKING:
    from ..units.base import UnitData
    from ..interactions import RadioEmission

from ..base import *
from ..geos import AsterGDEMQuerier, geod
from .core import *
from .antenna import Antenna, AntennaType
from .handlers import RadioEmissionHandler


class RadioManager:

    def __init__(self, querier: AsterGDEMQuerier):
        self.querier = querier
        self.active_emissions: RadioEmissionHandler = RadioEmissionHandler()

    def add_active_emission(self, emission: "RadioEmission") -> None:
        self.active_emissions.append(emission)

    def get_interference_units(
        self,
        signal: "RadioEmission",
        unit_datas: Dict[int, "UnitData"],
    ) -> List["UnitData"]:
        self.active_emissions.prune_before(signal.start_time)
        bucket = self.active_emissions.freq_map.get(signal.freq)
        if not bucket:
            return []
        units: List["UnitData"] = []
        for emission in bucket:
            if emission.from_uid == signal.from_uid:
                continue
            if emission.start_time >= signal.end_time or emission.end_time <= signal.start_time:
                continue
            unit_data = unit_datas.get(emission.from_uid)
            if unit_data is not None:
                units.append(unit_data)
        return units

    def get_sinr(
        self,
        from_unit: 'UnitData',
        to_unit: 'UnitData',
        freq: int,
        signal: Optional["RadioEmission"] = None,
        unit_datas: Optional[Dict[int, "UnitData"]] = None,
    ) -> float:
        """计算 SINR"""
        # 计算信号功率/路损
        signal_tx_power_dbm = from_unit.antennas.get_tx_power(from_unit.pose, to_unit.pose, freq)
        signal_rx_gain_db = to_unit.antennas.get_rx_gain(from_unit.pose, to_unit.pose, freq)
        signal_path_loss_db = self.get_path_loss(from_unit.pose, to_unit.pose, freq)

        # 获取干扰单元
        interf_units: List['UnitData'] = []
        if signal is not None and unit_datas is not None:
            interf_units = self.get_interference_units(signal, unit_datas)
        interf_tx_powers_dbm, interf_path_losses_db, interf_rx_gains_db = [], [], []
        for interf_unit in interf_units:
            interf_tx_power_dbm = interf_unit.antennas.get_tx_power(interf_unit.pose, to_unit.pose, freq)
            interf_tx_powers_dbm.append(interf_tx_power_dbm)
            interf_rx_gain_db = to_unit.antennas.get_rx_gain(interf_unit.pose, to_unit.pose, freq)
            interf_rx_gains_db.append(interf_rx_gain_db)
            interf_path_loss_db = self.get_path_loss(interf_unit.pose, to_unit.pose, freq)
            interf_path_losses_db.append(interf_path_loss_db)
        
        sinr = calculate_sinr_ratio(
            signal_tx_power_dbm=signal_tx_power_dbm,
            signal_rx_gain_db=signal_rx_gain_db,
            signal_path_loss_db=signal_path_loss_db,
            noise_power_dbm=-100.0,
            interf_tx_powers_dbm=np.array(interf_tx_powers_dbm),
            interf_rx_gains_db=np.array(interf_rx_gains_db),
            interf_path_losses_db=np.array(interf_path_losses_db),
        )

        interf_str = ""
        for u, tx_p, rx_g, pl in zip(interf_units, interf_tx_powers_dbm, interf_rx_gains_db, interf_path_losses_db):
            interf_str += f"[INTERF {u.name}] " + \
                f"tx_power: {tx_p:.3f}(dBm), " + \
                f"rx_gain: {rx_g:.3f}(dB), " + \
                f"path_loss: {pl:.3f}(dB)\n"
        logging.debug(
            f"[{from_unit.name}->{to_unit.name}]\n" + interf_str + \
            f"[SIGNAL] " + \
            f"distance: {from_unit.pose.distance(to_unit.pose):.3f}(m), " + \
            f"tx_power: {signal_tx_power_dbm:.3f}(dBm), " + \
            f"rx_gain: {signal_rx_gain_db:.3f}(dB), " + \
            f"path_loss: {signal_path_loss_db:.3f}(dB), " + \
            f"sinr: {sinr}"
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
            logging.exception(f"bt_loss error")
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
