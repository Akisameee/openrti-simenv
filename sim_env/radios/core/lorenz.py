import numpy as np
from sim_env.utils import njit_wrapper

@njit_wrapper(fastmath=True, cache=True)
def lorenz_rk4_step(x, y, z, dt, sigma, rho, beta):
    """标准的 Lorenz RK4 求解器"""
    # k1
    dx1 = sigma * (y - x)
    dy1 = x * (rho - z) - y
    dz1 = x * y - beta * z
    # k2
    x2 = x + 0.5 * dt * dx1
    y2 = y + 0.5 * dt * dy1
    z2 = z + 0.5 * dt * dz1
    dx2 = sigma * (y2 - x2)
    dy2 = x2 * (rho - z2) - y2
    dz2 = x2 * y2 - beta * z2
    # k3
    x3 = x + 0.5 * dt * dx2
    y3 = y + 0.5 * dt * dy2
    z3 = z + 0.5 * dt * dz2
    dx3 = sigma * (y3 - x3)
    dy3 = x3 * (rho - z3) - y3
    dz3 = x3 * y3 - beta * z3
    # k4
    x4 = x + dt * dx3
    y4 = y + dt * dy3
    z4 = z + dt * dz3
    dx4 = sigma * (y4 - x4)
    dy4 = x4 * (rho - z4) - y4
    dz4 = x4 * y4 - beta * z4

    x_new = x + (dt / 6.0) * (dx1 + 2 * dx2 + 2 * dx3 + dx4)
    y_new = y + (dt / 6.0) * (dy1 + 2 * dy2 + 2 * dy3 + dy4)
    z_new = z + (dt / 6.0) * (dz1 + 2 * dz2 + 2 * dz3 + dz4)
    return x_new, y_new, z_new

@njit_wrapper(fastmath=True, cache=True)
def generate_indices_kernel(length, pool_size, x0, y0, z0, warmup=300):
    """
    生成长度为 length 的索引序列，范围 [0, pool_size-1]
    """
    indices = np.empty(length, dtype=np.int64)
    x, y, z = x0, y0, z0
    
    # 预热
    for _ in range(warmup):
        x, y, z = lorenz_rk4_step(x, y, z, 0.05, 10.0, 28.0, 8.0/3.0)
        
    # 生成并实时归一化
    # 注意：为了性能，这里简化了归一化逻辑，假设 Lorenz X 轴大致在 [-20, 20] 之间
    # 如果需要极其精确的均匀分布，需要先生成 buffer 找 min/max，但这里为了速度做流式处理
    
    # 经验值：Lorenz X 轴范围大约是 -20 到 20，跨度 40
    approx_min = -20.0
    approx_range = 40.0
    
    for i in range(length):
        x, y, z = lorenz_rk4_step(x, y, z, 0.05, 10.0, 28.0, 8.0/3.0)
        
        # 归一化到 0~1
        norm = (x - approx_min) / approx_range
        
        # 映射到 pool_size
        idx = int(norm * pool_size)
        
        # 边界保护（处理溢出或下溢）
        if idx < 0: idx = 0
        elif idx >= pool_size: idx = pool_size - 1
            
        indices[i] = idx
        
    return indices
