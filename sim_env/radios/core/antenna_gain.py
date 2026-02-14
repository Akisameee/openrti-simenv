import numpy as np
import functools
from sim_env.utils import njit_wrapper

@njit_wrapper(fastmath=True, cache=True)
def antenna_pattern_gain(
    angle: float,
    width: float,
    decay: float
) -> float:
    return max(np.log10(np.abs(np.sinc(2 * angle / width))) * decay + 1, 0)

@functools.lru_cache(maxsize=512)
@njit_wrapper(fastmath=True, cache=True)
def get_antenna_gain(
    max_gain: float,
    min_gain: float,
    azimuth_width: float,
    elevation_width: float,
    azimuth_decay: float,
    elevation_decay: float,
    azimuth: float,
    elevation: float
) -> float:
    pattern_azim = antenna_pattern_gain(azimuth, azimuth_width, azimuth_decay)
    pattern_elev = antenna_pattern_gain(elevation, elevation_width, elevation_decay)
    return pattern_azim * pattern_elev * (max_gain - min_gain) + min_gain