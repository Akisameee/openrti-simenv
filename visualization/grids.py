import pygame
import math
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from visualization.base import *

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
        self.line_color = Color.GRAY
        self.text_color = Color.BLACK

    def _get_regular_interval(self, span: float, target_count: int) -> float:
        """计算规整的网格间隔（优先取0.01/0.02/0.05/0.1/0.2等易读值）"""
        base_interval = span / target_count  # 基础间隔
        regular_intervals = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0]
        
        # 找到最接近基础间隔的规整值
        for interval in regular_intervals:
            if interval >= base_interval * 0.5:
                return interval
        return regular_intervals[-1]
    
    def draw(self) -> None:
        """绘制适配缩放的经纬网格"""
        if not self.visualizer.dirty:
            self.visualizer.screen.blit(self.surface, (0, 0))
            return 
        
        self.surface.fill((0, 0, 0, 0)) # 清空 Surface (透明背景)
        # -------------------------- 1. 计算屏幕可视范围的经纬度跨度 --------------------------
        # 屏幕四个角的经纬度（转换为世界坐标）
        left_lon, top_lat = self.visualizer.screen_to_ll(0, 0)  # 左上角
        right_lon, bottom_lat = self.visualizer.screen_to_ll(self.width, self.height)  # 右下角

        # 计算经纬度跨度（可视范围大小）
        lon_span = abs(right_lon - left_lon)  # 经度跨度（东西方向）
        lat_span = abs(top_lat - bottom_lat)  # 纬度跨度（南北方向）

        # 处理极端情况（如缩放过大导致跨度为0）
        if lon_span < 1e-6:
            lon_span = 0.1
        if lat_span < 1e-6:
            lat_span = 0.1

        # -------------------------- 2. 动态计算网格间隔（确保10条左右线条） --------------------------
        lon_interval = self._get_regular_interval(lon_span, self.target_line_count)
        lat_interval = self._get_regular_interval(lat_span, int(self.target_line_count / self.width * self.height))

        # -------------------------- 3. 绘制经线（垂直）+ 底部经度标注 --------------------------
        start_lon = math.floor(left_lon / lon_interval) * lon_interval
        end_lon = math.ceil(right_lon / lon_interval) * lon_interval

        current_lon = start_lon
        while current_lon <= end_lon:
            # 计算经线在屏幕上的x坐标
            temp_postion = Position.from_lla(lon=current_lon, lat=0, alt=0)
            screen_x, _ = self.visualizer.position_to_screen(temp_postion)

            # 绘制屏幕内的经线（从顶部到底部边距）
            if 0 <= screen_x <= self.width:
                if abs(round(current_lon * 2) - current_lon * 2) < 1e-6:
                    # 底部经度标注
                    lon_dir = "E" if current_lon >= 0 else "W"
                    decimal_places = 1 if lon_interval >= 0.5 else 2
                    lon_text = f"{abs(current_lon):.{decimal_places}f}°{lon_dir}"
                    text_surface = self.small_font.render(lon_text, True, self.text_color.value)
                    # 文本位置：底部居中对齐经线
                    text_x = screen_x - text_surface.get_width() // 2
                    text_y = self.height - self.bottom_margin + 5
                    text_x = max(0, min(text_x, self.width - text_surface.get_width()))  # 边界修正
                    self.surface.blit(text_surface, (text_x, text_y))
                    pygame.draw.line(
                        self.surface, self.line_color.value, 
                        (screen_x, 0), (screen_x, self.height), 2
                    )
                else:
                    pygame.draw.line(
                        self.surface, self.line_color.with_opacity(0.5), 
                        (screen_x, 0), (screen_x, self.height), 1
                    )
            current_lon += lon_interval

        # -------------------------- 4. 绘制纬线（水平）+ 右侧纬度标注 --------------------------
        # 修复纬线范围计算（确保覆盖可视区域）
        start_lat = math.floor(min(bottom_lat, top_lat) / lat_interval) * lat_interval
        end_lat = math.ceil(max(bottom_lat, top_lat) / lat_interval) * lat_interval

        current_lat = start_lat
        while current_lat <= end_lat:
            # 计算纬线在屏幕上的y坐标（关键修复：使用正确的经纬度转换）
            temp_postion = Position.from_lla(lon=0, lat=current_lat, alt=0)
            _, screen_y = self.visualizer.position_to_screen(temp_postion)

            # 绘制屏幕内的纬线（从左侧到右侧，不考虑图例）
            if 0 <= screen_y <= self.height:
                if abs(round(current_lat * 2) - current_lat * 2) < 1e-6:
                    # 右侧纬度标注
                    lat_dir = "N" if current_lat >= 0 else "S"
                    decimal_places = 1 if lat_interval >= 0.5 else 2
                    lat_text = f"{abs(current_lat):.{decimal_places}f}°{lat_dir}"
                    text_surface = self.small_font.render(lat_text, True, self.text_color.value)
                    # 文本位置：右侧居中对齐纬线
                    text_x = self.width - text_surface.get_width() - self.right_margin  # 右侧边距内
                    text_y = screen_y - text_surface.get_height() // 2
                    text_y = max(0, min(text_y, self.height - text_surface.get_height()))  # 边界修正
                    self.surface.blit(text_surface, (text_x, text_y))
                    pygame.draw.line(
                        self.surface, self.line_color.value, 
                        (0, screen_y), (self.width, screen_y), 2
                    )
                else:
                    pygame.draw.line(
                        self.surface, self.line_color.with_opacity(0.5), 
                        (0, screen_y), (self.width, screen_y), 1
                    )
            current_lat += lat_interval

        self.visualizer.screen.blit(self.surface, (0, 0))