import numpy as np
from numpy.typing import NDArray

from sim_env.utils import njit_wrapper

@njit_wrapper(fastmath=True, cache=True)
def dbm_to_linear(dbm: float) -> float:
    """将 dBm 转换为线性功率 (mW)"""
    return 10.0**(dbm / 10.0)

@njit_wrapper(fastmath=True, cache=True)
def linear_to_db(linear: float) -> float:
    """将线性功率 (mW) 转换为 dBm"""
    if linear <= 0:
        return -300.0
    return 10.0 * np.log10(linear)

@njit_wrapper(fastmath=True, cache=True)
def calculate_sinr_ratio(
    signal_tx_power_dbm: float,
    signal_rx_gain_db: float,
    signal_path_loss_db: float,
    noise_power_dbm: float,
    interf_tx_powers_dbm: NDArray,
    interf_rx_gains_db: NDArray,
    interf_path_losses_db: NDArray,
    interf_power_factors: NDArray,
) -> float:
    """计算 SINR (dB)"""
    # 1. 信号功率 (S)
    signal_rx_power_dbm = signal_tx_power_dbm - signal_path_loss_db + signal_rx_gain_db
    signal_rx_power_linear = dbm_to_linear(signal_rx_power_dbm)
    # 2. 初始噪声功率 (N)
    total_noise_linear = dbm_to_linear(noise_power_dbm)
    # 3. 干扰功率 (I)
    if interf_tx_powers_dbm.size > 0:
        interf_rx_power_dbm_array = interf_tx_powers_dbm - interf_path_losses_db + interf_rx_gains_db
        for i, dbm in enumerate(interf_rx_power_dbm_array):
            total_noise_linear += dbm_to_linear(dbm) * interf_power_factors[i]
    # 4. 计算 SINR
    if total_noise_linear <= 0.0:
        return 300.0
    sinr_linear = signal_rx_power_linear / total_noise_linear
    return linear_to_db(sinr_linear)
