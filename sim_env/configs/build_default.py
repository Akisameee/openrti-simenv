from typing import Any, Dict, List, Tuple

from .base import *
from .utils import ensure_min_alt
from ..utils import CylinderRegion

SPAWN_POS = {
    Team.RED: Position.from_lla(118.6, 25.5, 1000.0),
    Team.BLUE: Position.from_lla(118.4, 25.5, 1000.0)
}

SPAWN_RADIUS = {
    Team.RED: 10000.0, Team.BLUE: 10000.0
}

FREQ_RANGES = [
    FrequencyRange(
        name="LINK11_HF", freq_min=2e6, freq_max=29.9999e6,
        protocol_type=ProtocolType.LINK11, split_interval=1e5, n_split=64
    ),
    FrequencyRange(
        name="LINK11_UHF", freq_min=225e6, freq_max=399.975e6,
        protocol_type=ProtocolType.LINK11, split_interval=1e6, n_split=64
    ),
    FrequencyRange(
        name="LINK16_UHF", freq_min=960e6, freq_max=1215e6,
        protocol_type=ProtocolType.LINK16, split_interval=3e6, n_split=64
    ),
]

N_UNITS = {
    Team.RED: (15, 10, 10, 5),
    Team.BLUE: (15, 10, 10, 5)
}

def default_attitude() -> Dict[str, float]:
    return Attitude.from_rpy(0.0, 0.0, 0.0).model_dump(mode="json")


def omni_pattern() -> Dict[str, Any]:
    return AntennaPatternVariantStruct.omni(
        OmniAntennaStruct(gain=-5.0)
    ).model_dump(mode="json")


def beam_pattern() -> Dict[str, Any]:
    return AntennaPatternVariantStruct.beam(
        BeamAntennaStruct(
            max_gain=5.0,
            min_gain=-13.5,
            beam_azimuth_beamwidth=1.5,
            beam_elevation_beamwidth=1.0,
            reference_system=ReferenceSystemEnum8.EntityCoordinates,
            azimuth_decay=0.5,
            elevation_decay=0.5,
        )
    ).model_dump(mode="json")


def get_radio_dicts(
    host_uid: int,
    networking_freq_band: FrequencyBand,
    txids: List[int],
    rxids: List[int],
) -> Tuple[List[int], List[int], List[Dict[str, Any]], List[Dict[str, Any]]]:
    transmitters: List[Dict[str, Any]] = []
    receivers: List[Dict[str, Any]] = []
    for index, radio_id in enumerate(txids):
        is_networking = index == 0
        transmitters.append({
            "host_uid": host_uid,
            "id": radio_id,
            "freq_band": (
                networking_freq_band if is_networking else FrequencyBand.empty()
            ).model_dump(mode="json"),
            "transmitted_power": 5.0 if is_networking else 15.0,
            "modulation_type": (
                ModulationType.BPSK.name if is_networking else ModulationType.QPSK.name
            ),
            "attitude": default_attitude(),
            "antenna_pattern": omni_pattern() if is_networking else beam_pattern(),
        })
    for index, radio_id in enumerate(rxids):
        is_networking = index == 0
        receivers.append({
            "host_uid": host_uid,
            "id": radio_id,
            "freq_band": (
                networking_freq_band if is_networking else FrequencyBand.empty()
            ).model_dump(mode="json"),
            "attitude": default_attitude(),
            "antenna_pattern": omni_pattern() if is_networking else beam_pattern(),
        })
    return txids, rxids, transmitters, receivers

def generate_init_env(
    team_spawn_pos: Dict[Team, Position] = SPAWN_POS,
    team_spawn_radius: Dict[Team, float] = SPAWN_RADIUS,
    freq_ranges: List[FrequencyRange] = FREQ_RANGES,
    team_n_units: Dict[Team, Tuple[int, int, int, int]] = N_UNITS,
    min_alt: float = 50.0,
    team_config_kwargs: Dict[Team, Dict[str, Any]] = None,
    **env_config_kwargs
) -> Dict[str, Any]:
    uid = 0
    cmd_unit_dicts: List[Dict[str, Any]] = []
    units_dict: List[Dict[str, Any]] = []
    radio_transmitter_dicts: List[Dict[str, Any]] = []
    radio_receiver_dicts: List[Dict[str, Any]] = []
    team_config_dicts: Dict[str, Dict[str, Any]] = {}
    next_txid = 0
    next_rxid = 0
    for team in [Team.RED, Team.BLUE]:
        networking_freq_band = NETWORKING_FREQ_BANDS[team].model_copy()
        team_config = {
            "freq_ranges": [freq_range.model_dump(mode="json") for freq_range in freq_ranges],
            "networking_freq_band": networking_freq_band.model_dump(mode="json"),
        }
        if team_config_kwargs is not None:
            team_config.update(team_config_kwargs[team])
        networking_freq_band = FrequencyBand.model_validate(team_config["networking_freq_band"])
        team_config_dicts[team.name] = team_config

        spawn_pos = team_spawn_pos[team]
        txids = list(range(next_txid, next_txid + 4))
        rxids = list(range(next_rxid, next_rxid + 4))
        next_txid += len(txids)
        next_rxid += len(rxids)
        txids, rxids, transmitters, receivers = get_radio_dicts(
            uid,
            networking_freq_band,
            txids,
            rxids,
        )
        radio_transmitter_dicts.extend(transmitters)
        radio_receiver_dicts.extend(receivers)
        cmd_unit_dict = {
            "uid": uid,
            "team": team.name,
            "type": UnitType.COMMAND.name,
            "pose": ensure_min_alt(Pose.from_pos(spawn_pos), min_alt).model_dump(),
            "txids": txids,
            "rxids": rxids,
        }
        uid += 1
        units_dict.append(cmd_unit_dict)
        cmd_unit_dicts.append(cmd_unit_dict)

        spawn_region=CylinderRegion(
            center=spawn_pos, radius=team_spawn_radius[team],
            alt_min=spawn_pos.alt - 100,
            alt_max=spawn_pos.alt + 100
        )
        for n_unit, unit_type in zip(
            team_n_units[team],
            (UnitType.RECON, UnitType.STRIKE, UnitType.JAM, UnitType.COMM)
        ):
            for idx in range(n_unit):
                unit_uid = uid + idx
                txids = list(range(next_txid, next_txid + 4))
                rxids = list(range(next_rxid, next_rxid + 4))
                next_txid += len(txids)
                next_rxid += len(rxids)
                txids, rxids, transmitters, receivers = get_radio_dicts(
                    unit_uid,
                    networking_freq_band,
                    txids,
                    rxids,
                )
                radio_transmitter_dicts.extend(transmitters)
                radio_receiver_dicts.extend(receivers)
                units_dict.append({
                    "uid": unit_uid,
                    "team": team.name,
                    "type": unit_type.name,
                    "pose": ensure_min_alt(spawn_region.rand_pose(), min_alt).model_dump(),
                    "txids": txids,
                    "rxids": rxids,
                })
            uid += n_unit

    for cmd_unit_dict in cmd_unit_dicts:
        cmd_unit_dict["all_tasks"] = [
            {
                "lifetime": None,
                "type": "RECON",
                "tid": 0,
                "target_uid": next(
                    unit_dict for unit_dict in units_dict
                    if unit_dict["team"] == t.name and unit_dict["type"] == "COMMAND"
                )["uid"],
                "position": spawn_pos.model_dump(),
                "resources": {"recon": 1},
            } for t, spawn_pos in team_spawn_pos.items() if t.name != cmd_unit_dict["team"]
        ]
    
    return {
        "time": 0.0,
        **env_config_kwargs,
        "team_configs": team_config_dicts,
        "unit_datas": units_dict,
        "radio_transmitters": radio_transmitter_dicts,
        "radio_receivers": radio_receiver_dicts,
        "radio_paths": []
    }
