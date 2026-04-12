import numpy as np
from numpy.typing import NDArray
from pyproj import Transformer
from typing import TYPE_CHECKING, List, Dict
if TYPE_CHECKING:
    from ..units import UnitData
    from ..geos import AsterGDEMQuerier

from .base import Pose
from .routes import AirRoute, BaseRoute

def _normalize_angle_array(angle: NDArray[np.float64]) -> NDArray[np.float64]:
    """批量归一化角度到 [-pi, pi]"""
    return (angle + np.pi) % (2 * np.pi) - np.pi

def _compute_kinematics_batch(
    curr_x: np.ndarray, curr_y: np.ndarray, curr_z: np.ndarray, 
    curr_yaw: np.ndarray, curr_pitch: np.ndarray,  # [新增] 传入当前 pitch
    tx: np.ndarray, ty: np.ndarray, tz: np.ndarray, targ_yaw: np.ndarray,
    kp_rho: np.ndarray, kp_alpha: np.ndarray, kp_beta: np.ndarray, kp_z: np.ndarray,
    v_max: np.ndarray, interval: float
):
    # 计算空间差值
    dx = tx - curr_x
    dy = ty - curr_y
    dz = tz - curr_z
    rho = np.hypot(dx, dy)
    dist = np.hypot(rho, dz) # [修改] 真实的 3D 距离，用于计算速度

    # 水平面目标方位角
    gamma = np.arctan2(dy, dx)
    alpha = _normalize_angle_array(gamma - curr_yaw)
    beta = _normalize_angle_array(targ_yaw - gamma)

    # 倒车判定
    # backwards_mask = np.abs(alpha) > np.pi / 2

    # ==========================================
    # 核心修改：真实的 Pitch 控制与 Z 轴运动学
    # ==========================================
    # 1. 计算目标俯仰角：直行时仰头(pitch>0)上坡；倒车时车尾上坡，车头需要朝下(pitch<0)
    target_pitch = np.arctan2(dz, rho)
    # target_pitch[backwards_mask] = np.arctan2(-dz[backwards_mask], rho[backwards_mask])

    # 2. 将原来的 kp_z 作为 Pitch 的 P 控制器增益
    pitch_error = _normalize_angle_array(target_pitch - curr_pitch)
    w_pitch = kp_z * pitch_error
    new_pitch = curr_pitch + w_pitch * interval
    # 限制 pitch 在垂直范围内，防止翻转死锁
    new_pitch = np.clip(new_pitch, -np.pi/2 + 0.01, np.pi/2 - 0.01)

    # ==========================================
    # 速度与航向计算
    # ==========================================
    v = kp_rho * dist
    v = np.minimum(v, v_max)
    
    # 倒车逻辑处理
    # v[backwards_mask] *= -1
    # alpha[backwards_mask] = _normalize_angle_array(alpha[backwards_mask] + np.pi)
    # beta[backwards_mask] = _normalize_angle_array(beta[backwards_mask] + np.pi)

    w_yaw = kp_alpha * alpha + kp_beta * beta
    new_yaw = _normalize_angle_array(curr_yaw + w_yaw * interval)

    # ==========================================
    # 3D 运动学位置更新
    # ==========================================
    # 此时 v 是沿着车头指向的纵向速度。需通过 pitch 分解到水平面 (v_xy) 和垂直轴 (v_z)
    v_xy = v * np.cos(new_pitch)
    v_z = v * np.sin(new_pitch)

    new_x = curr_x + v_xy * np.cos(curr_yaw) * interval
    new_y = curr_y + v_xy * np.sin(curr_yaw) * interval
    new_z = curr_z + v_z * interval  # Z 轴不再是瞬移，而是受制于俯仰角和车速

    # 模拟转弯倾斜
    new_roll = -0.5 * w_yaw

    return new_x, new_y, new_z, new_yaw, new_roll, new_pitch

# ==========================================
# 重构后的 MobilityManager
# ==========================================

class MobilityManager:
    def __init__(self, querier: "AsterGDEMQuerier"):
        self.querier = querier
        self.unit_datas: List["UnitData"] = []
        self.routes: List[BaseRoute] = []
        
        # 将超参数改为列表存储，与 poses 一一对应
        self.kp_rhos: List[float] = []
        self.kp_alphas: List[float] = []
        self.kp_betas: List[float] = []
        self.kp_zs: List[float] = []
        self.v_maxs: List[float] = []

        self._lla_to_utm: Transformer = Pose._lla_to_utm
        self._utm_to_lla: Transformer = Pose._utm_to_lla
    
    def add(
        self, 
        unit_data: "UnitData",
        kp_rho: float = 1.0, 
        kp_alpha: float = 3.0, 
        kp_beta: float = -0.5, 
        kp_z: float = 2.0,
        v_max: float = 200.0  # 新增默认最大速度，可自定义
    ) -> None:
        """
        添加一对 Pose 和 Target 时，一并记录它专属的控制参数。
        """
        self.unit_datas.append(unit_data)
        route = AirRoute(self.querier, unit_data.pose, unit_data.target)
        self.routes.append(route)
        
        self.kp_rhos.append(kp_rho)
        self.kp_alphas.append(kp_alpha)
        self.kp_betas.append(kp_beta)
        self.kp_zs.append(kp_z)
        self.v_maxs.append(v_max)

    def update_unit(self, unit_data: "UnitData") -> None:
        for i, data in enumerate(self.unit_datas):
            if data.uid == unit_data.uid:
                self.routes[i].update_target(unit_data.target)
                break

    def update(self, interval: float) -> None:
        if len(self.unit_datas) == 0: return

        # 1. 批量提取 LLA 和姿态数据 (指定 dtype 有助于 Numba 类型推导)
        curr_lla = np.array([data.pose.lla for data in self.unit_datas], dtype=np.float64)
        curr_rpy = np.array([data.pose.rpy for data in self.unit_datas], dtype=np.float64)
        targ_lla = np.array([route.next_waypoint.lla for route in self.routes], dtype=np.float64)
        targ_yaw = np.array([route.next_waypoint.yaw for route in self.routes], dtype=np.float64)

        curr_yaw = curr_rpy[:, 2]
        curr_pitch = curr_rpy[:, 1]

        # 2. LLA -> UTM
        curr_x, curr_y, curr_z = self._lla_to_utm.transform(
            curr_lla[:, 0], curr_lla[:, 1], curr_lla[:, 2]
        )
        tx, ty, tz = self._lla_to_utm.transform(
            targ_lla[:, 0], targ_lla[:, 1], targ_lla[:, 2]
        )

        # 3. 准备超参数数组
        arr_kp_rho = np.array(self.kp_rhos, dtype=np.float64)
        arr_kp_alpha = np.array(self.kp_alphas, dtype=np.float64)
        arr_kp_beta = np.array(self.kp_betas, dtype=np.float64)
        arr_kp_z = np.array(self.kp_zs, dtype=np.float64)
        arr_v_max = np.array(self.v_maxs, dtype=np.float64)

        # 4. 调用独立的计算函数 (完美兼容 Numba 编译)
        new_x, new_y, new_z, new_yaw, new_roll, new_pitch = _compute_kinematics_batch(
            curr_x, curr_y, curr_z, curr_yaw, curr_pitch,
            tx, ty, tz, targ_yaw,
            arr_kp_rho, arr_kp_alpha, arr_kp_beta, arr_kp_z,
            arr_v_max, interval
        )

        # 5. UTM -> LLA
        new_lla_0, new_lla_1, new_lla_2 = self._utm_to_lla.transform(new_x, new_y, new_z)

        # 6. 写回数据到 Pose 对象
        for i in range(len(self.unit_datas)):
            self.unit_datas[i].pose.lla = (new_lla_0[i], new_lla_1[i], new_lla_2[i])
            self.unit_datas[i].pose.rpy = (new_roll[i], new_pitch[i], new_yaw[i])