import math
from typing import Optional, Tuple, Type, Union

import pygame
from enum import Enum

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

ColorValue = Color | Tuple[int, int, int] | Tuple[int, int, int, int]


class Shape:
    """形状类"""
    def __init__(
        self,
        size: float = 1.0,
        color: ColorValue = Color.BLACK,
        opacity: float = 1.0,
        shadow_color: Optional[ColorValue] = None,
        shadow_offset: Tuple[int, int] = (2, 3),
    ):
        self.size = size
        self.opacity = opacity
        self.shadow_offset = shadow_offset
        self.set_color(color)
        self.set_shadow_color(shadow_color)

    def _normalize_color(self, color: ColorValue, opacity: float = 1.0) -> Tuple[int, int, int, int]:
        if isinstance(color, Color):
            return color.with_opacity(opacity)
        if len(color) == 3:
            return (*color, int(max(0.0, min(1.0, opacity)) * 255))
        return color

    def set_color(self, color: ColorValue) -> None:
        if isinstance(color, Color):
            self.color = color.with_opacity(self.opacity)
        else:
            self.color = self._normalize_color(color, self.opacity)

    def set_shadow_color(self, color: Optional[ColorValue]) -> None:
        self.shadow_color = None if color is None else self._normalize_color(color)

    def draw_polygon(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int],
        points: list[Tuple[float, float]],
    ) -> None:
        screen_x, screen_y = screen_pos
        draw_points = [(screen_x + point[0], screen_y + point[1]) for point in points]
        if self.shadow_color is not None:
            shadow_points = [
                (x + self.shadow_offset[0], y + self.shadow_offset[1])
                for x, y in draw_points
            ]
            pygame.draw.polygon(surface, self.shadow_color, shadow_points)
        pygame.draw.polygon(surface, self.color, draw_points)

    def draw_overlay_polygon(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int],
        points: list[Tuple[float, float]],
    ) -> None:
        min_x = min(point[0] for point in points)
        max_x = max(point[0] for point in points)
        min_y = min(point[1] for point in points)
        max_y = max(point[1] for point in points)
        pad = max(abs(self.shadow_offset[0]), abs(self.shadow_offset[1]), 2) + 2
        width = int(math.ceil(max_x - min_x + pad * 2))
        height = int(math.ceil(max_y - min_y + pad * 2))
        overlay = pygame.Surface((width, height), pygame.SRCALPHA)
        origin = (-min_x + pad, -min_y + pad)
        overlay_points = [(x + origin[0], y + origin[1]) for x, y in points]
        if self.shadow_color is not None:
            shadow_points = [
                (x + self.shadow_offset[0], y + self.shadow_offset[1])
                for x, y in overlay_points
            ]
            pygame.draw.polygon(overlay, self.shadow_color, shadow_points)
        pygame.draw.polygon(overlay, self.color, overlay_points)
        surface.blit(
            overlay,
            (
                int(round(screen_pos[0] - origin[0])),
                int(round(screen_pos[1] - origin[1])),
            ),
        )

    def draw_rect(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        if self.shadow_color is not None:
            pygame.draw.rect(
                surface,
                self.shadow_color,
                rect.move(self.shadow_offset),
            )
        pygame.draw.rect(surface, self.color, rect)

    def draw(self, surface: pygame.Surface, **kwargs) -> None:
        raise NotImplementedError

class CircleShape(Shape):
    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        pygame.draw.circle(surface, self.color, screen_pos, self.size)

class SquareShape(Shape):
    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        screen_x, screen_y = screen_pos
        size = self.size / math.sqrt(2)
        self.draw_rect(
            surface,
            pygame.Rect(screen_x - size, screen_y - size, size * 2, size * 2),
        )

class TriangleUpShape(Shape):
    def __init__(self, size: float = 1.0, color: Color = Color.BLACK, opacity: float = 1.0):
        super().__init__(size, color, opacity)
        self.points = [
            (0, -size),
            (-int(size / 2 * math.sqrt(3)), size // 2),
            (int(size / 2 * math.sqrt(3)), size // 2),
        ]

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_polygon(surface, screen_pos, self.points)

class TriangleDownShape(Shape):
    def __init__(self, size: float = 1.0, color: Color = Color.BLACK, opacity: float = 1.0):
        super().__init__(size, color, opacity)
        self.points = [
            (0, size),
            (-int(size / 2 * math.sqrt(3)), -size // 2),
            (int(size / 2 * math.sqrt(3)), -size // 2),
        ]

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_polygon(surface, screen_pos, self.points)

class DiamondShape(Shape):
    def __init__(self, size: float = 1.0, color: Color = Color.BLACK, opacity: float = 1.0):
        super().__init__(size, color, opacity)
        self.points = [
            (0, -size),
            (size, 0),
            (0, size),
            (-size, 0),
        ]

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_polygon(surface, screen_pos, self.points)

class StarShape(Shape):
    def __init__(self, size: float = 1.0, color: Color = Color.BLACK, opacity: float = 1.0):
        super().__init__(size, color, opacity)
        outer_radius = size
        inner_radius = size * 0.4
        self.points = []
        for i in range(10):
            angle = math.pi / 2 - i * math.pi / 5
            if i % 2 == 0:
                x = outer_radius * math.cos(angle)
                y = -outer_radius * math.sin(angle)
            else:
                x = inner_radius * math.cos(angle)
                y = -inner_radius * math.sin(angle)
            self.points.append((x, y))

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_polygon(surface, screen_pos, self.points)

UNIT_SHAPES: Dict[UnitType, Type[Shape]] = {
    UnitType.BASE: CircleShape,
    UnitType.COMMAND: StarShape,
    UnitType.RECON: DiamondShape,
    UnitType.JAM: TriangleUpShape,
    UnitType.STRIKE: TriangleDownShape,
    UnitType.COMM: SquareShape,
}


class PlayTriangleShape(Shape):
    def __init__(
        self,
        size: float = 96,
        color: ColorValue = (0, 0, 0, 180),
        shadow_color: Optional[ColorValue] = (0, 0, 0, 100),
    ):
        super().__init__(size, color, shadow_color=shadow_color)
        self.points = [
            (-size * 0.15, -size * 0.26),
            (-size * 0.15, size * 0.26),
            (size * 0.25, 0),
        ]

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_overlay_polygon(surface, screen_pos, self.points)


class StopSquareShape(Shape):
    def __init__(
        self,
        size: float = 96,
        color: ColorValue = (0, 0, 0, 180),
        shadow_color: Optional[ColorValue] = (0, 0, 0, 100),
    ):
        super().__init__(size, color, shadow_color=shadow_color)
        half_size = size * 0.26
        self.points = [
            (-half_size, -half_size),
            (half_size, -half_size),
            (half_size, half_size),
            (-half_size, half_size),
        ]

    def draw(self, surface: pygame.Surface, screen_pos: Tuple[int, int], **kwargs) -> None:
        self.draw_overlay_polygon(surface, screen_pos, self.points)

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

def draw_transparent_rect(
    surface: pygame.Surface,
    rect: pygame.Rect,
    color: Tuple[int, int, int, int],
) -> None:
    if rect.width <= 0 or rect.height <= 0:
        return
    overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
    overlay.fill(color)
    surface.blit(overlay, rect.topleft)
