import math

from sim_env.utils import njit_wrapper


@njit_wrapper(fastmath=True, cache=True)
def q_function(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2.0))


@njit_wrapper(fastmath=True, cache=True)
def clamp_ber(ber: float) -> float:
    if ber <= 0.0:
        return 0.0
    if ber >= 0.5:
        return 0.5
    return ber


@njit_wrapper(fastmath=True, cache=True)
def calculate_ber(
    sinr_db: float,
    modulation_value: int,
    spectral_efficiency: float,
) -> float:
    if spectral_efficiency <= 0.0:
        return 0.5

    sinr_linear = 10.0 ** (sinr_db / 10.0)
    ebn0 = sinr_linear / spectral_efficiency
    if ebn0 <= 0.0:
        return 0.5

    m = float(modulation_value)
    k = spectral_efficiency

    if modulation_value == 2 or modulation_value == 4:
        return clamp_ber(q_function(math.sqrt(2.0 * ebn0)))

    if modulation_value == 8:
        ber = (2.0 / k) * q_function(math.sqrt(2.0 * k * ebn0) * math.sin(math.pi / m))
        return clamp_ber(ber)

    sqrt_m = math.sqrt(m)
    ber = (
        (4.0 / k)
        * (1.0 - 1.0 / sqrt_m)
        * q_function(math.sqrt(3.0 * k * ebn0 / (m - 1.0)))
    )
    return clamp_ber(ber)


@njit_wrapper(fastmath=True, cache=True)
def calculate_success_probability(
    sinr_db: float,
    modulation_value: int,
    spectral_efficiency: float,
    n_bits: int,
    max_bit_errors: int = 0,
) -> float:
    if n_bits <= 0:
        return 1.0
    if max_bit_errors >= n_bits:
        return 1.0
    ber = calculate_ber(sinr_db, modulation_value, spectral_efficiency)
    if ber <= 0.0:
        return 1.0
    if ber >= 1.0:
        return 0.0

    success_probability = math.exp(float(n_bits) * math.log1p(-ber))
    if max_bit_errors <= 0:
        return success_probability

    one_minus_ber = 1.0 - ber
    if one_minus_ber <= 0.0:
        return 0.0

    term = success_probability
    ber_ratio = ber / one_minus_ber
    for error_count in range(1, max_bit_errors + 1):
        term *= (float(n_bits - error_count + 1) / float(error_count)) * ber_ratio
        success_probability += term
    if success_probability >= 1.0:
        return 1.0
    return success_probability
