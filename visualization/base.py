import pygame
import math
from enum import Enum
from typing import Tuple

from sim_env.base import *
from sim_env.mobility import *
from sim_env.units import *

# 颜色定义
class Color(Enum):
    RED = (255, 0, 0)
    BLUE = (0, 0, 255)
    GREEN = (0, 255, 0)
    YELLOW = (255, 255, 0)
    PURPLE = (255, 0, 255)
    CYAN = (0, 255, 255)
    WHITE = (255, 255, 255)
    BLACK = (0, 0, 0)
    GRAY = (128, 128, 128)
    DARK_RED = (139, 0, 0)
    DARK_BLUE = (0, 0, 139)

    def faded(self, strength: float) -> tuple[int, int, int, int]:
        """返回偏白的淡色，用于弱化视觉权重。"""
        strength = max(0.0, min(1.0, strength))
        return (
            255 - int((255 - self.value[0]) * strength),
            255 - int((255 - self.value[1]) * strength),
            255 - int((255 - self.value[2]) * strength),
            int(strength * 100),
        )

    def with_opacity(self, opacity: float) -> tuple[int, int, int, int]:
        """返回带真实透明度的颜色。"""
        opacity = max(0.0, min(1.0, opacity))
        return (*self.value, int(opacity * 255))

# 队伍类型颜色映射
TEAM_COLORS = {
    Team.RED: Color.RED,
    Team.BLUE: Color.BLUE,
}

class ShapeType(Enum):
    CIRCLE = "circle"
    SQUARE = "square"
    TRIANGLE_UP = "triangle_up"
    TRIANGLE_DOWN = "triangle_down"
    DIAMOND = "diamond"
    STAR = "star"

UNIT_SHAPES = {
    UnitType.BASE: ShapeType.CIRCLE,
    UnitType.COMMAND: ShapeType.STAR,
    UnitType.RECON: ShapeType.DIAMOND,
    UnitType.JAM: ShapeType.TRIANGLE_UP,
    UnitType.STRIKE: ShapeType.TRIANGLE_DOWN,
    UnitType.COMM: ShapeType.SQUARE,
}

class Shape:
    """形状类"""
    def __init__(
        self,
        color: Color = Color.BLACK,
        alpha: float = 1.0
    ):
        self.color: Tuple[int, int, int, int] = color.with_opacity(alpha)
    
    def draw(
        self,
        surface: pygame.Surface,
        **kwargs
    ) -> None:
        raise NotImplementedError
    
class RangeCircle(Shape):
    """圆形范围"""
    def __init__(
        self,
        width: int = 2,
        color: Color = Color.BLACK,
        alpha: float = 1.0
    ):
        super().__init__(color, alpha)
        self.width = width

    def draw(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int],
        radius: float,
        **kwargs
    ) -> None:
        pygame.draw.circle(surface, self.color, screen_pos, radius, self.width)
    
class LineArrow(Shape):
    """箭头类"""
    def __init__(
        self,
        length: int = 7,
        angle: float = 30.0,
        width: int = 2,
        color: Color = Color.BLACK,
        alpha: float = 1.0
    ):
        super().__init__(color, alpha)
        self.length = length  # 固定箭头长度
        self.angle = math.radians(angle)  # 固定分叉角度（30度）
        self.width = width
        
        # 预计算三角函数值（固定角度，无需重复计算）
        self.cos_theta = math.cos(self.angle)  # cos(30°)
        self.sin_theta = math.sin(self.angle)  # sin(30°)
        self.cos_neg_theta = math.cos(-self.angle)  # cos(-30°) = cos(30°)
        self.sin_neg_theta = math.sin(-self.angle)  # sin(-30°) = -sin(30°)

    def draw(
        self,
        surface: pygame.Surface,
        start_pos: Tuple[int, int],
        end_pos: Tuple[int, int],
        **kwargs
    ) -> None:
        # 绘制主线段
        pygame.draw.line(surface, self.color, start_pos, end_pos, self.width)
        
        # 计算起点到终点的向量
        dx = end_pos[0] - start_pos[0]
        dy = end_pos[1] - start_pos[1]
        line_length = math.hypot(dx, dy)
        
        # 线段过短时不绘制箭头头
        if line_length < 5:
            return
        
        # 归一化方向向量（仅这一步需要实时计算，因线段方向可变）
        dx_normalized = dx / line_length
        dy_normalized = dy / line_length
        
        # 计算箭头头的两个侧点（使用预计算的三角函数值）
        # 左侧点：方向向量旋转+arrow_angle
        left_x = end_pos[0] - self.length * (
            dx_normalized * self.cos_theta - dy_normalized * self.sin_theta
        )
        left_y = end_pos[1] - self.length * (
            dx_normalized * self.sin_theta + dy_normalized * self.cos_theta
        )
        
        # 右侧点：方向向量旋转-arrow_angle
        right_x = end_pos[0] - self.length * (
            dx_normalized * self.cos_neg_theta - dy_normalized * self.sin_neg_theta
        )
        right_y = end_pos[1] - self.length * (
            dx_normalized * self.sin_neg_theta + dy_normalized * self.cos_neg_theta
        )
        
        # 绘制箭头头（三角形）
        pygame.draw.polygon(
            surface, self.color,
            [end_pos, (left_x, left_y), (right_x, right_y)]
        )

class RangeFan(Shape):
    def __init__(
        self,
        width: int = 2,
        color: Color = Color.BLACK,
        alpha: float = 1.0
    ):
        super().__init__(color, alpha)
        self.width = width

    def draw(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int],
        radius: float,
        angle: float,
        azimuth: float = 0.0,  # 单位朝向（角度，0表示向上/正北）
        **kwargs
    ):
        """绘制扇形边界线"""
        screen_x, screen_y = screen_pos
        if radius < 5:
            return
        
        fan_half_rad = angle / 2  # 半角（弧度），例如60度→30度弧度

        # 1. 计算arc所需的矩形（包含整个圆的外接矩形）
        # 矩形左上角坐标 = 中心 - 半径（确保圆心在矩形中心）
        arc_rect = pygame.Rect(
            screen_x - radius, screen_y - radius,
            radius * 2, radius * 2
        )
        
        # 2. 计算扇形的起始/结束角度（适配pygame的角度系统）
        # 扇形起始角 = 中心角 - 半角；结束角 = 中心角 + 半角
        start_angle = -azimuth - fan_half_rad
        end_angle = -azimuth + fan_half_rad
        
        # 3. 绘制弧线
        pygame.draw.arc(
            surface, self.color, arc_rect,
            -end_angle, -start_angle, self.width
        )

        # 4. 绘制扇形的两条半径线
        # 计算弧线起点坐标
        start_x = screen_x + radius * math.cos(start_angle)
        start_y = screen_y + radius * math.sin(start_angle)
        # 计算弧线终点坐标
        end_x = screen_x + radius * math.cos(end_angle)
        end_y = screen_y + radius * math.sin(end_angle)
        
        # 绘制半径线
        pygame.draw.line(
            surface, self.color,
            (screen_x, screen_y), (start_x, start_y), self.width
        )
        pygame.draw.line(
            surface, self.color,
            (screen_x, screen_y), (end_x, end_y), self.width
        )

def draw_dashed_line(
    surface: pygame.Surface,
    color: Union[Color, Tuple[int, int, int]],
    start_pos: Tuple[int, int],
    end_pos: Tuple[int, int],
    dash_length: int = 10,
    space_length: int = 5,
    width: int = 1
):
    """
    绘制一条虚线
    :param surface: 目标 Surface
    :param color: 颜色 (R, G, B)
    :param start_pos: 起点坐标 (x, y)
    :param end_pos: 终点坐标 (x, y)
    :param dash_length: 每一段实线的长度
    :param space_length: 每一段空格的长度
    :param width: 线宽
    """
    if isinstance(color, Color):
        color = color.value

    origin = pygame.Vector2(start_pos)
    target = pygame.Vector2(end_pos)
    
    # 计算总距离和方向向量
    distance = origin.distance_to(target)
    if distance == 0: return
    
    direction = (target - origin).normalize()
    
    # 计算需要画多少段
    current_pos = origin
    step_length = dash_length + space_length
    num_dashes = int(distance / step_length)
    
    for _ in range(num_dashes):
        # 绘制实线段
        end_segment = current_pos + direction * dash_length
        pygame.draw.line(surface, color, current_pos, end_segment, width)
        # 跳过空格部分，更新到下一段起点
        current_pos += direction * step_length
    
    # 补齐最后一段（可选，防止末尾留出太大空白）
    remaining_dist = current_pos.distance_to(target)
    if remaining_dist > 0:
        end_segment = current_pos + direction * min(dash_length, remaining_dist)
        pygame.draw.line(surface, color, current_pos, end_segment, width)
