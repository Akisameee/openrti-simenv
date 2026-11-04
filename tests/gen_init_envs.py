import sys
import os
import zipfile
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from sim_env.common import *
from sim_env.geos import AsterGDEMQuerier
from sim_env.mobility import *
from sim_env.radios import *
from sim_env.schemas import *
from sim_env.units import *
from sim_env.utils import CylinderRegion
from gen_olsrv2_envs import make_scene

querier = AsterGDEMQuerier()

SPAWN_POS = {
    Team.Red: Position.from_lla(118.6, 25.5, 1000.0),
    Team.Blue: Position.from_lla(118.4, 25.5, 1000.0),
}

SPAWN_RADIUS = {
    Team.Red: 10000.0,
    Team.Blue: 10000.0,
}

FREQ_RANGES = [
    FrequencyRange(
        name="BASE_HF",
        freq_min=2e6,
        freq_max=29.9999e6,
        protocol_type=ProtocolType.Base,
        split_interval=1e5,
        n_split=64,
    ),
    FrequencyRange(
        name="BASE_UHF_LOW",
        freq_min=225e6,
        freq_max=399.975e6,
        protocol_type=ProtocolType.Base,
        split_interval=1e6,
        n_split=64,
    ),
    FrequencyRange(
        name="BASE_UHF_HIGH",
        freq_min=960e6,
        freq_max=1215e6,
        protocol_type=ProtocolType.Base,
        split_interval=3e6,
        n_split=64,
    ),
]

N_UNITS = {
    Team.Red: (15, 10, 10, 5),
    Team.Blue: (15, 10, 10, 5),
}


def ensure_min_alt(position: Position, min_altitude: float) -> Position:
    position.alt = max(position.alt, querier.query_point(position.lon, position.lat) + min_altitude)
    return position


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
    freq_ranges: List[FrequencyRange],
    txids: List[int],
    rxids: List[int],
) -> Tuple[
    List[int],
    List[int],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    List[ProtocolType],
]:
    networking_protocol = next(
        (
            freq_range.protocol_type for freq_range in freq_ranges
            if freq_range.freq_min <= networking_freq_band.freq_min
            and freq_range.freq_max >= networking_freq_band.freq_max
        ),
        None,
    )
    if networking_protocol is None:
        raise ValueError(f"组网频段 {networking_freq_band} 不属于任何协议频段")
    protocol_types = [networking_protocol]
    protocol_types.extend(
        freq_ranges[(index - 1) % len(freq_ranges)].protocol_type
        for index in range(1, max(len(txids), len(rxids)))
    )
    transmitters: List[Dict[str, Any]] = []
    receivers: List[Dict[str, Any]] = []
    for index, radio_id in enumerate(txids):
        is_networking = index == 0
        transmitters.append({
            "host_uid": host_uid,
            "id": radio_id,
            "protocol_type": protocol_types[index].name,
            "transmitted_power": 5.0 if is_networking else 15.0,
            "modulation_type": (
                ModulationType.BPSK.name if is_networking else ModulationType.QPSK.name
            ),
            "antenna_pattern": 0 if is_networking else 1,
        })
        if is_networking:
            transmitters[-1]["freq_band"] = networking_freq_band.model_dump(mode="json")
    for index, radio_id in enumerate(rxids):
        is_networking = index == 0
        receivers.append({
            "host_uid": host_uid,
            "id": radio_id,
            "protocol_type": protocol_types[index].name,
            "antenna_pattern": 0 if is_networking else 1,
        })
        if is_networking:
            receivers[-1]["freq_band"] = networking_freq_band.model_dump(mode="json")
    return txids, rxids, transmitters, receivers, protocol_types


def get_unit_protocol_type(protocol_types: List[ProtocolType]) -> ProtocolType:
    unique_types = set(protocol_types)
    if ProtocolType.Link11 in unique_types and ProtocolType.Link16 in unique_types:
        return ProtocolType.Converter
    if len(unique_types) == 1:
        return next(iter(unique_types))
    return ProtocolType.Unknown


def generate_init_env(
    team_spawn_pos: Dict[Team, Position] = SPAWN_POS,
    team_spawn_radius: Dict[Team, float] = SPAWN_RADIUS,
    freq_ranges: List[FrequencyRange] = FREQ_RANGES,
    team_n_units: Dict[Team, Tuple[int, int, int, int]] = N_UNITS,
    min_alt: float = 50.0,
    team_config_kwargs: Dict[Team, Dict[str, Any]] = None,
    **env_config_kwargs,
) -> Dict[str, Any]:
    uid = 0
    cmd_unit_dicts: List[Dict[str, Any]] = []
    units_dict: List[Dict[str, Any]] = []
    radio_transmitter_dicts: List[Dict[str, Any]] = []
    radio_receiver_dicts: List[Dict[str, Any]] = []
    team_config_dicts: Dict[str, Dict[str, Any]] = {}
    next_txid = 0
    next_rxid = 0
    for team in [Team.Red, Team.Blue]:
        networking_freq_band = NETWORKING_FREQ_BANDS[team].model_copy()
        team_config = {
            "freq_ranges": [freq_range.model_dump(mode="json") for freq_range in freq_ranges],
            "networking_freq_band": networking_freq_band.model_dump(mode="json"),
        }
        if team_config_kwargs is not None:
            team_config.update(team_config_kwargs[team])
        networking_freq_band = FrequencyBand.model_validate(team_config["networking_freq_band"])
        team_freq_ranges = [
            FrequencyRange.model_validate(freq_range)
            for freq_range in team_config["freq_ranges"]
        ]
        team_config_dicts[team.name] = team_config

        spawn_pos = team_spawn_pos[team]
        txids = list(range(next_txid, next_txid + 4))
        rxids = list(range(next_rxid, next_rxid + 4))
        next_txid += len(txids)
        next_rxid += len(rxids)
        txids, rxids, transmitters, receivers, protocol_types = get_radio_dicts(
            uid,
            networking_freq_band,
            team_freq_ranges,
            txids,
            rxids,
        )
        radio_transmitter_dicts.extend(transmitters)
        radio_receiver_dicts.extend(receivers)
        cmd_unit_dict = {
            "uid": uid,
            "team": team.name,
            "type": UnitType.Command.name,
            "protocol_type": get_unit_protocol_type(protocol_types).name,
            "pose": ensure_min_alt(Pose.from_pos(spawn_pos), min_alt).model_dump(),
            "txids": txids,
            "rxids": rxids,
        }
        uid += 1
        units_dict.append(cmd_unit_dict)
        cmd_unit_dicts.append(cmd_unit_dict)

        spawn_region = CylinderRegion(
            center=spawn_pos,
            radius=team_spawn_radius[team],
            alt_min=spawn_pos.alt - 100,
            alt_max=spawn_pos.alt + 100,
        )
        for n_unit, unit_type in zip(
            team_n_units[team],
            (UnitType.Recon, UnitType.Strike, UnitType.Jam, UnitType.Comm),
        ):
            for idx in range(n_unit):
                unit_uid = uid + idx
                txids = list(range(next_txid, next_txid + 4))
                rxids = list(range(next_rxid, next_rxid + 4))
                next_txid += len(txids)
                next_rxid += len(rxids)
                txids, rxids, transmitters, receivers, protocol_types = get_radio_dicts(
                    unit_uid,
                    networking_freq_band,
                    team_freq_ranges,
                    txids,
                    rxids,
                )
                radio_transmitter_dicts.extend(transmitters)
                radio_receiver_dicts.extend(receivers)
                units_dict.append({
                    "uid": unit_uid,
                    "team": team.name,
                    "type": unit_type.name,
                    "protocol_type": get_unit_protocol_type(protocol_types).name,
                    "pose": ensure_min_alt(spawn_region.rand_pose(), min_alt).model_dump(),
                    "txids": txids,
                    "rxids": rxids,
                })
            uid += n_unit

    for cmd_unit_dict in cmd_unit_dicts:
        cmd_unit_dict["all_tasks"] = [
            {
                "lifetime": None,
                "type": "Recon",
                "tid": 0,
                "target_uid": next(
                    unit_dict for unit_dict in units_dict
                    if unit_dict["team"] == t.name and unit_dict["type"] == "Command"
                )["uid"],
                "position": spawn_pos.model_dump(),
                "resources": {"recon": 1},
            } for t, spawn_pos in team_spawn_pos.items() if t.name != cmd_unit_dict["team"]
        ]

    return {
        "time": 0.0,
        **env_config_kwargs,
        "team_configs": team_config_dicts,
        "antenna_patterns": [omni_pattern(), beam_pattern()],
        "unit_datas": units_dict,
        "radio_transmitters": radio_transmitter_dicts,
        "radio_receivers": radio_receiver_dicts,
        "radio_paths": [],
    }

def save_env(env_dict: dict, name: str):
    SimulationConfig.from_env_dict(env_dict).to_env_file(
        f"./resources/init_envs/{name}.json"
    )
    print(f"保存环境配置: {name}")

def archive_envs(source_dir: str, output_zip: str):
    if not os.path.exists(source_dir):
        print(f"错误: 目录 {source_dir} 不存在")
        return
    with zipfile.ZipFile(output_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(source_dir):
            for file in files:
                if file.endswith('.json'):
                    file_path = os.path.join(root, file)
                    zipf.write(file_path, arcname=file)
    print(f"所有 JSON 配置已打包至: {os.path.abspath(output_zip)}")

# # ========================= 基础配置 =========================
base_41_41 = generate_init_env()
save_env(base_41_41, "base_41_41")

offline_41_41 = make_scene(generate_init_env(enable_protocol_sim=False))
save_env(offline_41_41, "offline_41_41")

# ========================= 大规模仿真配置 =========================
LARGE_SPWAN_POS = {
    Team.Red: Position.from_lla(119.0, 25.5, 1000.0),
    Team.Blue: Position.from_lla(118.0, 25.5, 1000.0)
}
LARGE_SPWAN_RADIUS = {Team.Red: 100000.0, Team.Blue: 100000.0}
base_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.Red: (200, 100, 100, 100),
        Team.Blue: (200, 100, 100, 100)
    },
    n_unit_federate=5,
    n_topology_federate=5,
)
save_env(base_501_501, "base_501_501")

offline_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.Red: (200, 100, 100, 100),
        Team.Blue: (200, 100, 100, 100)
    },
    enable_protocol_sim=False,
    n_unit_federate=5,
    n_topology_federate=5,
)
save_env(offline_501_501, "offline_501_501")

# archive_envs("./resources/init_envs/", "init_envs.zip")
