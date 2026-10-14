import pygame
import math
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from visualization.common import *
from visualization.utils import blit_midleft, blit_midtop

class GridShape:
    """
    负责绘制适配缩放的经纬网格，并进行缓存优化。
    """
    def __init__(self, visualizer: 'PygameVisualizer') -> None:
        self.visualizer = visualizer
        self.surface = pygame.Surface(
            self.visualizer.screen.get_size(),
            pygame.SRCALPHA
        )
        self.width = self.visualizer.width
        self.height = self.visualizer.height
        self.center = self.visualizer.center
        self.small_font = self.visualizer.small_font
        
        self.bottom_margin = 30  # 底部边距（避免经度标注被遮挡）
        self.right_margin = 10   # 右侧边距（避免纬度标注超出屏幕）
        self.target_line_count = 10 # 目标经纬线数量
        self.line_color = Color.Gray
        self.text_color = Color.Black

    def _get_regular_interval(self, span: float, target_count: int) -> float:
        """计算规整的网格间隔（优先取0.01/0.02/0.05/0.1/0.2等易读值）"""
        base_interval = span / max(target_count, 1)
        magnitude = 10 ** math.floor(math.log10(base_interval))
        for step in (1, 2, 5, 10):
            interval = step * magnitude
            if interval >= base_interval * (1 - 1e-12):
                return interval
        return 10 * magnitude

    def _lon_to_screen_x(self, lon: float) -> int:
        return round((lon - self.center.lon) * self.visualizer.scale + self.visualizer.offset_x)

    def _lat_to_screen_y(self, lat: float) -> int:
        return round(-(lat - self.center.lat) * self.visualizer.scale + self.visualizer.offset_y)
    
    def draw(self) -> None:
        """绘制适配缩放的经纬网格"""
        if not self.visualizer.underlay_dirty:
            self.visualizer.screen.blit(self.surface, (0, 0))
            return 
        
        self.surface.fill((0, 0, 0, 0)) # 清空 Surface (透明背景)
        # -------------------------- 1. 计算屏幕可视范围的经纬度跨度 --------------------------
        # 屏幕四个角的经纬度（转换为世界坐标）
        left_lon, top_lat = self.visualizer.screen_to_ll(0, 0)  # 左上角
        right_lon, bottom_lat = self.visualizer.screen_to_ll(self.width, self.height)  # 右下角

        # 计算经纬度跨度（可视范围大小）
        lon_span = self.width / self.visualizer.scale  # 经度跨度（东西方向）
        lat_span = self.height / self.visualizer.scale  # 纬度跨度（南北方向）

        # 处理极端情况（如缩放过大导致跨度为0）
        if lon_span < 1e-6:
            lon_span = 0.1
        if lat_span < 1e-6:
            lat_span = 0.1

        # -------------------------- 2. 动态计算网格间隔（确保10条左右线条） --------------------------
        lon_interval = self._get_regular_interval(lon_span, self.target_line_count)
        lat_interval = self._get_regular_interval(lat_span, int(self.target_line_count / self.width * self.height))

        # -------------------------- 3. 绘制经线（垂直）+ 底部经度标注 --------------------------
        start_lon_idx = math.floor(left_lon / lon_interval)
        end_lon_idx = math.ceil(right_lon / lon_interval)

        for lon_idx in range(start_lon_idx, end_lon_idx + 1):
            current_lon = lon_idx * lon_interval
            # 计算经线在屏幕上的x坐标
            screen_x = self._lon_to_screen_x(current_lon)

            # 绘制屏幕内的经线（从顶部到底部边距）
            if 0 <= screen_x <= self.width:
                if abs(round(current_lon * 2) - current_lon * 2) < 1e-6:
                    # 底部经度标注
                    lon_dir = "E" if current_lon >= 0 else "W"
                    decimal_places = 1 if lon_interval >= 0.5 else 2
                    lon_text = f"{abs(current_lon):.{decimal_places}f}°{lon_dir}"
                    text_surface = self.small_font.render(lon_text, True, self.text_color.value)
                    text_y = self.height - self.bottom_margin + 5
                    text_x = max(
                        text_surface.get_width() // 2,
                        min(screen_x, self.width - text_surface.get_width() // 2),
                    )
                    blit_midtop(self.surface, text_surface, text_x, text_y)
                    pygame.draw.line(
                        self.surface, self.line_color.value, 
                        (screen_x, 0), (screen_x, self.height), 2
                    )
                else:
                    pygame.draw.line(
                        self.surface, self.line_color.with_opacity(0.5), 
                        (screen_x, 0), (screen_x, self.height), 1
                    )

        # -------------------------- 4. 绘制纬线（水平）+ 右侧纬度标注 --------------------------
        # 修复纬线范围计算（确保覆盖可视区域）
        start_lat_idx = math.floor(min(bottom_lat, top_lat) / lat_interval)
        end_lat_idx = math.ceil(max(bottom_lat, top_lat) / lat_interval)

        for lat_idx in range(start_lat_idx, end_lat_idx + 1):
            current_lat = lat_idx * lat_interval
            # 计算纬线在屏幕上的y坐标（关键修复：使用正确的经纬度转换）
            screen_y = self._lat_to_screen_y(current_lat)

            # 绘制屏幕内的纬线（从左侧到右侧，不考虑图例）
            if 0 <= screen_y <= self.height:
                if abs(round(current_lat * 2) - current_lat * 2) < 1e-6:
                    # 右侧纬度标注
                    lat_dir = "N" if current_lat >= 0 else "S"
                    decimal_places = 1 if lat_interval >= 0.5 else 2
                    lat_text = f"{abs(current_lat):.{decimal_places}f}°{lat_dir}"
                    text_surface = self.small_font.render(lat_text, True, self.text_color.value)
                    text_x = self.width - text_surface.get_width() - self.right_margin  # 右侧边距内
                    text_y = max(
                        text_surface.get_height() // 2,
                        min(screen_y, self.height - text_surface.get_height() // 2),
                    )
                    blit_midleft(self.surface, text_surface, text_x, text_y)
                    pygame.draw.line(
                        self.surface, self.line_color.value, 
                        (0, screen_y), (self.width, screen_y), 2
                    )
                else:
                    pygame.draw.line(
                        self.surface, self.line_color.with_opacity(0.5), 
                        (0, screen_y), (self.width, screen_y), 1
                    )

        self.visualizer.screen.blit(self.surface, (0, 0))
