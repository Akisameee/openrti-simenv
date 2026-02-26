import logging
import json

from .base import *
from sim_env.geos import AsterGDEMQuerier

def get_antennas(n_band: int, antenna_kwargs: dict) -> List[Dict[str, Any]]:
    return [
        {
            "type": AntennaType.TRANSMITTER.name,
            **antenna_kwargs
        } for _ in range(n_band)
    ] + [
        {
            "type": AntennaType.RECEIVER.name,
            **antenna_kwargs
        } for _ in range(n_band)
    ]

querier = AsterGDEMQuerier()
def ensure_min_alt(position: Position, min_altitude: float) -> Position:
    position.alt = max(position.alt, querier.query_point(position.lon, position.lat) + min_altitude)
    return position

def get_env(name: str) -> Dict[str, Any]:
    with open(f"sim_env/configs/init_envs/{name}.json", "r") as f:
        env_dict = json.load(f)
    return env_dict
