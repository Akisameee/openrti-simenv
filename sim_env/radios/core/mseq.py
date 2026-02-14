import numpy as np
from sim_env.utils import njit_wrapper

@njit_wrapper(cache=True)
def _generate_m_sequence(length, seed=0xACE1):
    """
    使用 Numba 优化的 m序列生成
    """
    reg = seed & 0xFFFF
    seq = np.empty(length, dtype=np.uint8)

    for i in range(length):
        bit = reg & 1
        seq[i] = bit

        # 反馈逻辑: x^16 + x^14 + x^13 + x^11 + 1
        # 对应位偏移: 0, 2, 3, 5
        new_bit = (
            (reg >> 0) ^
            (reg >> 2) ^
            (reg >> 3) ^
            (reg >> 5)
        ) & 1
        reg = (reg >> 1) | (new_bit << 15)

    return seq

@njit_wrapper(cache=True)
def generate_m_sequence(length=65535, pool_size=64, seed=0xACE1):
    """
    直接生成 0 ~ value_range - 1 的整数序列，避免生成中间庞大的位数组
    """
    bits_per_int = 6
    integers = np.empty(length, dtype=np.int32)
    
    reg = seed & 0xFFFF
    
    for i in range(length):
        val = 0
        # 每次抽取 bits_per_int 个位组合成整数
        for _ in range(bits_per_int):
            bit = reg & 1
            val = (val << 1) | bit
            
            # LFSR 状态更新
            new_bit = ((reg >> 0) ^ (reg >> 2) ^ (reg >> 3) ^ (reg >> 5)) & 1
            reg = (reg >> 1) | (new_bit << 15)
            
        integers[i] = val % pool_size

    return integers