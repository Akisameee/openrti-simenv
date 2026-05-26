from typing import Dict, List

from .base import *
from .utils import get_antennas, ensure_min_alt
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

omni_antenna_kwargs = {
    "type": AntennaType.OMNI,
    "transmit_power": 5.0,
    "max_gain": -5.0,
    "min_gain": -13.5,
    "azimuth_width": 1.5,
    "elevation_width": 1.0,
    "azimuth_decay": 0.0,
    "elevation_decay": 0.0,
    "freq_band": FrequencyBand.empty().model_dump(mode="json")
}

transceive_antenna_kwargs = {
    "type": AntennaType.TRANSCEIVER,
    "transmit_power": 15.0,
    "max_gain": 5.0,
    "min_gain": -13.5,
    "azimuth_width": 1.5,
    "elevation_width": 1.0,
    "azimuth_decay": 0.5,
    "elevation_decay": 0.5
}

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
    team_config_dicts: Dict[str, Dict[str, Any]] = {}
    for team in [Team.RED, Team.BLUE]:
        team_config = {
            "freq_ranges": [freq_range.model_dump(mode="json") for freq_range in freq_ranges],
            "networking_freq_band": FrequencyBand.from_midpoint(3e7, 1e5).model_dump(mode="json"),
        }
        if team_config_kwargs is not None:
            team_config.update(team_config_kwargs[team])
        team_config_dicts[team.name] = team_config

        spawn_pos = team_spawn_pos[team]
        cmd_unit_dict = {
            "uid": uid,
            "team": team.name,
            "type": UnitType.COMMAND.name,
            "pose": ensure_min_alt(Pose.from_pos(spawn_pos), min_alt).model_dump(),
            "antennas": [
                omni_antenna_kwargs,
                *(transceive_antenna_kwargs.copy() for _ in range(3))
            ],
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
            units_dict += [
                {
                    "uid": uid + idx,
                    "team": team.name,
                    "type": unit_type.name,
                    "pose": ensure_min_alt(spawn_region.rand_pose(), min_alt).model_dump(),
                    "antennas": [
                        omni_antenna_kwargs,
                        *(transceive_antenna_kwargs.copy() for _ in range(3))
                    ],
                } for idx in range(n_unit)
            ]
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
        "link_datas": []
    }
