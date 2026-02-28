import numpy as np
from pyproj import Transformer
from typing import TYPE_CHECKING, List, Dict, Optional
if TYPE_CHECKING:
    from ..units import UnitData

from .base import Pose

class MobilityManager:
    def __init__(
        self,
        # poses: List[Pose],
        # targets: List[Optional[Pose]],
        unit_datas: List["UnitData"],
        kp_rho: float = 1.0,    # 距离增益
        kp_alpha: float = 3.0,  # 目标方向夹角增益
        kp_beta: float = -0.5,  # 最终朝向偏差增益
        kp_z: float = 2.0       # 高度 P 控制增益
    ):
        # self.poses = poses
        # self.targets = targets
        self.unit_datas = unit_datas

        self._lla_to_utm: Transformer = Pose._lla_to_utm
        self._utm_to_lla: Transformer = Pose._utm_to_lla
        # 控制参数
        self.kp_rho = kp_rho
        self.kp_alpha = kp_alpha
        self.kp_beta = kp_beta
        self.kp_z = kp_z
    
    # def add(self, pose: Pose, target: Optional[Pose] = None) -> None:
    #     self.poses.append(pose)
    #     self.targets.append(target)
    def add(self, unit_data: "UnitData") -> None:
        self.unit_datas.append(unit_data)

    @staticmethod
    def _normalize_angle(angle: np.ndarray) -> np.ndarray:
        """批量归一化角度到 [-pi, pi]"""
        return (angle + np.pi) % (2 * np.pi) - np.pi

    def update(self, interval: float) -> None:
        """
        使用 NumPy 批量更新所有 Pose 的位置和姿态
        """
        n = len(self.unit_datas)
        if n == 0:
            return

        # 1. 提取当前状态矩阵 (N, 6) -> x, y, z, roll, pitch, yaw
        # 注：这里使用 .enu 属性获取投影坐标
        states = np.zeros((n, 6))
        valid_mask = np.array([data.target is not None for data in self.unit_datas])
        
        if not np.any(valid_mask):
            return

        for i, data in enumerate(self.unit_datas):
            states[i, :3] = data.pose.enu
            states[i, 3:] = data.pose.rpy

        # 2. 提取目标状态矩阵
        targets_mat = np.zeros((n, 4)) # target_x, target_y, target_z, target_yaw
        for i, data in enumerate(self.unit_datas):
            if data.target is not None:
                targets_mat[i, :3] = data.target.enu
                targets_mat[i, 3] = data.target.yaw

        # 仅对有目标的 Pose 进行计算
        curr = states[valid_mask]
        targ = targets_mat[valid_mask]
        
        x, y, z = curr[:, 0], curr[:, 1], curr[:, 2]
        yaw = curr[:, 5]
        
        tx, ty, tz = targ[:, 0], targ[:, 1], targ[:, 2]
        tyaw = targ[:, 3]

        # 3. 计算误差变量 (MoveToPose 核心)
        dx = tx - x
        dy = ty - y
        rho = np.hypot(dx, dy)
        
        # 目标方位角
        gamma = np.arctan2(dy, dx)
        
        # alpha: 目标方向与当前车头的夹角
        alpha = self._normalize_angle(gamma - yaw)
        
        # beta: 目标最终朝向与目标方向的夹角
        beta = self._normalize_angle(tyaw - gamma)

        # 4. 计算控制律 v, w
        # 允许倒车逻辑：如果 alpha 超过 90 度，反向行驶
        v = self.kp_rho * rho
        
        # 限制 alpha 在 [-pi/2, pi/2] 以支持倒车
        backwards_mask = np.abs(alpha) > np.pi / 2
        v[backwards_mask] *= -1
        # 调整 alpha 以便在倒车时也能正确转向
        alpha[backwards_mask] = self._normalize_angle(alpha[backwards_mask] + np.pi)
        beta[backwards_mask] = self._normalize_angle(beta[backwards_mask] + np.pi)

        w = self.kp_alpha * alpha + self.kp_beta * beta

        # 5. 运动学模型积分更新
        # 更新朝向
        new_yaw = self._normalize_angle(yaw + w * interval)
        
        # 更新位置 (严格受控于当前朝向)
        new_x = x + v * np.cos(yaw) * interval
        new_y = y + v * np.sin(yaw) * interval
        
        # 垂直位置 P 控制
        new_z = z + (tz - z) * self.kp_z * interval

        # 更新 Roll/Pitch (根据要求模拟倾斜)
        new_roll = -0.5 * w  # 模拟转弯时的协调转弯倾斜
        new_pitch = np.zeros_like(new_z) # 简化

        # 6. 写回数据到 Pose 对象
        updated_indices: List[int] = np.where(valid_mask)[0]
        for idx, i in enumerate(updated_indices):
            # 更新 ENU 会自动通过 setter 触发 LLA 变换
            self.unit_datas[i].pose.enu = (new_x[idx], new_y[idx], new_z[idx])
            self.unit_datas[i].pose.rpy = (new_roll[idx], new_pitch[idx], new_yaw[idx])

    # def update(self, interval: float, speed: float = 5.0) -> None:
    #     """
    #     测试用：匀速直线运动
    #     所有 Pose 将以固定 speed (m/s) 向目标直线移动
    #     """
    #     n = len(self.poses)
    #     if n == 0:
    #         return

    #     for i, p in enumerate(self.poses):
    #         self.targets[i].patch(p)