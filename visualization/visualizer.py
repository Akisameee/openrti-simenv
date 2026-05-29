import os
import pygame
os.environ['SDL_AUDIODRIVER'] = 'dummy'
import math
import time
import logging
from typing import TYPE_CHECKING, Dict, Optional, Tuple, List

from sim_env.monitor_federate import MonitorFederate
from sim_env.base import *
from sim_env.interactions import RadioEmission
from sim_env.mobility import *
from sim_env.units import *
from sim_env.radios import RadioPath, RadioPathHandler, RadioEmissionHandler
from sim_env.configs import SimulationConfig
from visualization.base import *
from visualization.unit_shape import *
from visualization.path_shape import *
from visualization.grids import *
from visualization.contours import *


class PygameVisualizer(MonitorFederate):
    def __init__(
        self,
        config: SimulationConfig,
        fom_path: str = "./sim_env/simenv.xml",
        width: int = 2000, height: int = 1200,
        fps: int = 60
    ) -> None:
        super().__init__(config, fom_path)
        self.width = width
        self.height = height
        self.fps = fps
        
        # Pygame 初始化
        pygame.init()
        self.screen = pygame.display.set_mode(
            (width, height)
        )
        pygame.display.set_caption("Simluation Visualizer")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont('Arial', 16)
        self.small_font = pygame.font.SysFont('Arial', 12)
        self.large_font = pygame.font.SysFont('Arial', 32)
        
        # 坐标转换参数
        lon_center = sum(unit_data.pose.lon for unit_data in config.unit_datas) / len(config.unit_datas)
        lat_center = sum(unit_data.pose.lat for unit_data in config.unit_datas) / len(config.unit_datas)
        self.center: Position = Position.from_lla(lon_center, lat_center, 0.0)
        self.scale = 5000  # 缩放因子
        self.offset_x = width // 2
        self.offset_y = height // 2

        # Unit 显示相关
        self.unit_datas: UnitDataHandler = UnitDataHandler(
            config.unit_datas,
            after_add=self.after_unit_data_reflect_init,
            after_remove=self.after_unit_data_remove,
        )
        self.unit_shapes: Dict[int, UnitShape] = {}

        # Path 显示相关
        self.radio_paths: RadioPathHandler = RadioPathHandler(
            config.radio_paths,
            after_add=self.after_path_reflect_init,
            after_remove=self.after_path_remove,
            freq_ranges=config.freq_ranges,
        )
        self.path_shapes: Dict[Tuple[int, int, Tuple[int, int]], PathShape] = {}
        self.path_surface = pygame.Surface((width, height), pygame.SRCALPHA)
        self.radio_emissions = RadioEmissionHandler(freq_ranges=config.freq_ranges)
        self.path_flash_until: Dict[Tuple[int, int, Tuple[int, int]], float] = {}
        self.path_flash_duration = 0.25

        # 网格和等高线显示
        self.grid_shape = GridShape(self)
        self.contour_shape = ContoursShape(self)
        
        # 选择跟踪的单位
        self.selected_units: List[UnitData] = []  # 改为列表，支持多选
        self.camera_follow = False
        
        # 框选相关变量
        self.selecting = False
        self.select_start_pos = None
        self.select_end_pos = None
        
        # 右键设置路径点相关
        self.right_click_pos = None

        # 添加地图拖拽和缩放相关变量
        self.dragging_map = False
        self.drag_map_start_pos = None
        self.min_scale = 500   # 最小缩放
        self.max_scale = 50000  # 最大缩放

        self.legend_surface = None
        self.create_legend_surface()
        
        # 上次更新时间
        self.last_update_time = 0
        self.last_window_params = self.window_params
        self.drag_dirty = True
        self.zoom_dirty = True

        pygame.display.update()

    def after_unit_data_reflect_init(self, unit_data: UnitData) -> None:
        self.unit_shapes[unit_data.uid] = UnitShape(self, unit_data)

    def after_unit_data_remove(self, unit_data: UnitData) -> None:
        self.unit_shapes.pop(unit_data.uid, None)

    def after_path_reflect_init(self, radio_path: RadioPath) -> None:
        self.path_shapes[radio_path.key] = PathShape(self, radio_path)

    def after_path_remove(self, radio_path: RadioPath) -> None:
        self.path_shapes.pop(radio_path.key, None)
        self.path_flash_until.pop(radio_path.key, None)

    @property
    def dirty(self) -> bool:
        return self.drag_dirty or self.zoom_dirty
    
    @dirty.setter
    def dirty(self, value: bool) -> None:
        self.drag_dirty = value
        self.zoom_dirty = value
        
    @property
    def window_params(self) -> Tuple[float, float, float]:
        return self.offset_x, self.offset_y, self.scale
    
    @property
    def dx(self) -> float:
        return self.offset_x - self.last_window_params[0]
    
    @property
    def dy(self) -> float:
        return self.offset_y - self.last_window_params[1]


    def ll_to_screen(self, lon: float, lat: float) -> Tuple[int, int]:
        """将经纬度坐标投影到屏幕坐标"""
        # 简化的投影：将经纬度视为平面坐标
        x = (lon - self.center.lon) * self.scale + self.offset_x
        y = - (lat - self.center.lat) * self.scale + self.offset_y
        return int(x), int(y)
    
    def screen_to_ll(self, screen_x: int, screen_y: int) -> Tuple[float, float]:
        """将屏幕坐标转换为世界坐标（经纬度）"""
        lon = (screen_x - self.offset_x) / self.scale + self.center.lon
        lat = (self.offset_y - screen_y) / self.scale + self.center.lat
        return lon, lat
    
    def length_to_screen(self, length: float) -> float:
        """将距离投影到屏幕坐标"""
        return length * self.scale
    
    def screen_to_length(self, screen_length: float) -> float:
        """将屏幕坐标投影到距离"""
        return screen_length / self.scale
    
    def position_to_screen(self, posture: Position) -> Tuple[int, int]:
        """将位置信息投影到屏幕坐标"""
        return self.ll_to_screen(posture.lon, posture.lat)
    
    def llbbox_to_rect(self, area: LLBBox) -> pygame.Rect:
        """将经纬度范围投影到屏幕坐标"""
        x1, y1 = self.ll_to_screen(area.lon_min, area.lat_max)
        x2, y2 = self.ll_to_screen(area.lon_max, area.lat_min)
        return pygame.Rect(x1, y1, x2 - x1, y2 - y1)
    
    def rect_to_llbbox(self, rect: pygame.Rect) -> LLBBox:
        """将屏幕坐标投影到经纬度范围"""
        lon_min, lat_max = self.screen_to_ll(rect.left, rect.top)
        lon_max, lat_min = self.screen_to_ll(rect.right, rect.bottom)
        return LLBBox(
            lon_min=lon_min, lon_max=lon_max,
            lat_min=lat_min, lat_max=lat_max
        )
    
    def create_legend_surface(self) -> None:
        """预渲染图例"""
        # 创建一个透明Surface
        self.legend_surface = pygame.Surface((180, self.screen.get_height()), pygame.SRCALPHA)
        
        row_height = 25
        icon_size = 20
        icon_left = 0
        icon_center_x = icon_left + icon_size // 2
        text_x = icon_left + icon_size + 8
        y_offset = 10

        def blit_text(text: str, y: int) -> None:
            text_surface = self.font.render(text, True, Color.BLACK.value)
            text_rect = text_surface.get_rect(midleft=(text_x, y + icon_size // 2))
            self.legend_surface.blit(text_surface, text_rect)

        for team, color in TEAM_COLORS.items():
            # 绘制颜色方块
            pygame.draw.rect(
                self.legend_surface,
                color.value,
                (icon_left, y_offset, icon_size, icon_size),
            )
            # 绘制文本
            blit_text(team.name, y_offset)
            y_offset += row_height
        
        # 绘制存活/死亡图例
        pygame.draw.rect(
            self.legend_surface,
            Color.GRAY.value,
            (icon_left, y_offset, icon_size, icon_size),
        )
        blit_text("DESTROYED", y_offset)
        y_offset += row_height

        temp_shape = UnitShape(self)
        temp_shape.size = 10
        for unit_type, shape_type in UNIT_SHAPES.items():
            if unit_type == UnitType.BASE: continue
            temp_shape.shape = shape_type
            temp_shape.points.clear()
            # 绘制颜色方块
            temp_shape.draw_shape(self.legend_surface, (icon_center_x, y_offset + icon_size // 2))
            # 绘制文本
            blit_text(unit_type.name, y_offset)
            y_offset += row_height

    def draw_legend(self) -> None:
        """绘制预渲染的图例"""
        if self.legend_surface:
            self.screen.blit(self.legend_surface, (10, 10))
    
    def draw_simulation_info(self) -> None:
        """绘制仿真信息"""
        right = self.width - 20

        def blit_right(surface: pygame.Surface, y: int) -> None:
            rect = surface.get_rect(topright=(right, y))
            self.screen.blit(surface, rect)

        # 仿真时间
        time_text = self.font.render(f"Simulation Time: {self.time:.2f}s", True, Color.BLACK.value)
        blit_right(time_text, 20)
        
        # 单位数量统计
        red_alive = len(self.unit_datas.get_units(team=Team.RED, alive=True))
        blue_alive = len(self.unit_datas.get_units(team=Team.BLUE, alive=True))
        red_total = len(self.unit_datas.get_units(team=Team.RED))
        blue_total = len(self.unit_datas.get_units(team=Team.BLUE))
        
        count_text = self.font.render(
            f"Red: {red_alive}/{red_total} Blue: {blue_alive}/{blue_total}",
            True, Color.BLACK.value
        )
        blit_right(count_text, 50)
        
        # 选中单位信息
        if self.selected_units:
            selected_count = len(self.selected_units)
            if selected_count == 1:
                selected_unit = self.selected_units[0]
                info_text = self.font.render(
                    f"Selected: {selected_unit.name}",
                    True, Color.BLACK.value
                )
                blit_right(info_text, 80)

                lon, lat, alt = selected_unit.pose.lla
                roll, pitch, yaw = selected_unit.pose.rpy
                unit_info_text = self.font.render(
                    f"Pose: llh({lon:.2f}, {lat:.2f}, {alt:.2f}) " + \
                    f"rpy({roll:.2f}, {pitch:.2f}, {yaw:.2f})",
                    True, Color.BLACK.value
                )
                blit_right(unit_info_text, 100)

                target_lon, target_lat, target_alt = selected_unit.target.lla
                target_roll, target_pitch, target_yaw = selected_unit.target.rpy
                unit_info_text = self.font.render(
                    f"Target: llh({target_lon:.2f}, {target_lat:.2f}, {target_alt:.2f}) " + \
                    f"rpy({target_roll:.2f}, {target_pitch:.2f}, {target_yaw:.2f})",
                    True, Color.BLACK.value
                )
                blit_right(unit_info_text, 120)

                unit_info_text = self.font.render(
                    f"State: {selected_unit.state.name}",
                    True, Color.BLACK.value
                )
                blit_right(unit_info_text, 140)
            else:
                info_text = self.font.render(f"Selected: {selected_count} units", True, Color.BLACK.value)
                blit_right(info_text, 80)
        
    def handle_events(self) -> bool:
        """处理Pygame事件"""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False
                elif event.key == pygame.K_f:
                    self.camera_follow = not self.camera_follow
                elif event.key == pygame.K_c:
                    self.selected_units.clear()
                    self.camera_follow = False
                elif event.key == pygame.K_SPACE:
                    if self.paused: self.play()
                    else: self.pause()
                    self.dirty = True
            
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:  # 左键点击
                    if pygame.key.get_mods() & pygame.KMOD_SHIFT:
                        self.select_unit_at_pos(event.pos, add_to_selection=True)
                    else:
                        self.select_unit_at_pos(event.pos, add_to_selection=False)
                    self.selecting = True
                    self.select_start_pos = event.pos
                    self.select_end_pos = event.pos
                    self.dirty = True
                elif event.button == 3:  # 右键点击 - 开始拖拽地图
                    self.dragging_map = True
                    self.drag_map_start_pos = event.pos
                    self.drag_map_start_offset = (self.offset_x, self.offset_y)
                elif event.button == 4:  # 滚轮向上 - 放大
                    self.zoom_at_pos(event.pos, 1.2)
                elif event.button == 5:  # 滚轮向下 - 缩小
                    self.zoom_at_pos(event.pos, 0.8)
                    
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1:  # 左键释放
                    self.selecting = False
                    if self.select_start_pos and self.select_end_pos:
                        self.box_select_units(self.select_start_pos, self.select_end_pos)
                    self.select_start_pos = None
                    self.select_end_pos = None
                    self.dirty = True
                elif event.button == 3:  # 右键释放
                    if self.dragging_map and self.drag_map_start_pos and \
                        not self.check_drag_map(
                            self.drag_map_start_offset,
                            (self.offset_x, self.offset_y)
                        ):
                        # 如果拖拽距离很小，认为是右键点击设置路径点
                        if self.selected_units:
                            self.set_waypoint_for_selected(event.pos)
                    self.dragging_map = False
                    self.drag_map_start_pos = None
                    
            elif event.type == pygame.MOUSEMOTION:
                if self.selecting and self.select_start_pos:
                    self.select_end_pos = event.pos
                    self.dirty = True
                elif self.dragging_map and self.drag_map_start_pos:
                    # 拖拽地图
                    self.drag_map(event.pos)
        
        return True
    
    def select_unit_at_pos(self, pos, add_to_selection: bool = False) -> None:
        """在点击位置选择单位"""
        if not add_to_selection:
            self.selected_units.clear()
        mouse_x, mouse_y = pos
        min_distance = float('inf')
        closest_unit: Optional[UnitData] = None
        
        for unit_data in self.unit_datas.available_units:
            if unit_data.alive:  # 只选择存活的单位
                screen_x, screen_y = self.position_to_screen(unit_data.pose)
                distance = math.sqrt((screen_x - mouse_x)**2 + (screen_y - mouse_y)**2)
                if distance < 20 and distance < min_distance:  # 20像素内的点击有效
                    min_distance = distance
                    closest_unit = unit_data
        
        if closest_unit and closest_unit not in self.selected_units:
            self.selected_units.append(closest_unit)
    
    def box_select_units(self, start_pos: Tuple[int, int], end_pos: Tuple[int, int]) -> None:
        """框选单位"""
        x1, y1 = start_pos
        x2, y2 = end_pos
        # 计算选框的边界
        left = min(x1, x2)
        right = max(x1, x2)
        top = min(y1, y2)
        bottom = max(y1, y2)
        
        # 清空当前选择（除非按住Ctrl）
        if not (pygame.key.get_mods() & pygame.KMOD_CTRL):
            self.selected_units.clear()
        # 检查每个单位是否在选框内
        for unit_data in self.unit_datas.available_units:
            if unit_data.alive:
                screen_x, screen_y = self.position_to_screen(unit_data.pose)
                if (left <= screen_x <= right and 
                    top <= screen_y <= bottom and
                    unit_data not in self.selected_units):
                    self.selected_units.append(unit_data)
    
    def set_waypoint_for_selected(self, pos: Tuple[int, int]) -> None:
        """为选中的单位设置路径点"""
        if not self.selected_units:
            return
        # 将屏幕坐标转换为世界坐标
        target_lon, target_lat = self.screen_to_ll(pos[0], pos[1])
        # 为每个选中的单位设置路径点
        alt = self.contour_shape.querier.query_point(target_lon, target_lat) + 50.0
        target_position = Position.from_lla(
            target_lon, target_lat, alt
        )
        if (pygame.key.get_mods() & pygame.KMOD_CTRL):
            self.add_waypoint([data.uid for data in self.selected_units], target_position)
        else:
            self.set_waypoint([data.uid for data in self.selected_units], target_position)

    def drag_map(self, current_pos: Tuple[int, int]) -> None:
        """拖拽地图移动"""
        if not self.drag_map_start_pos:
            return
        # 更新偏移量
        self.offset_x += current_pos[0] - self.drag_map_start_pos[0]
        self.offset_y += current_pos[1] - self.drag_map_start_pos[1]
        # 更新拖拽起始位置为当前位置，实现连续拖拽
        self.drag_map_start_pos = current_pos
        self.drag_dirty = True

    def zoom_at_pos(self, pos: Tuple[int, int], zoom_factor: float) -> None:
        """以鼠标位置为中心进行缩放"""
        # 记录缩放前的鼠标位置对应的世界坐标
        mouse_x, mouse_y = pos
        old_lon, old_lat = self.screen_to_ll(mouse_x, mouse_y)
        # 更新缩放因子
        new_scale = self.scale * zoom_factor
        new_scale = max(self.min_scale, min(self.max_scale, new_scale))
        if new_scale != self.scale:
            # 计算缩放后的新偏移，使鼠标位置保持不变
            self.scale = new_scale
            new_x, new_y = self.ll_to_screen(old_lon, old_lat)
            self.offset_x += mouse_x - new_x
            self.offset_y += mouse_y - new_y
            self.zoom_dirty = True

    def check_drag_map(
        self,
        start_offset: Tuple[int, int],
        end_offset: Tuple[int, int],
    ) -> bool:
        """判断地图拖拽是否显著（用于区分右键点击和拖拽）"""
        distance = np.sqrt(
            (start_offset[0] - end_offset[0]) ** 2 +
            (start_offset[1] - end_offset[1]) ** 2
        )
        return distance > 10
    
    def draw_selection_box(self) -> None:
        """绘制选择框"""
        if self.selecting and self.select_start_pos and self.select_end_pos:
            x1, y1 = self.select_start_pos
            x2, y2 = self.select_end_pos
            
            # 绘制半透明选择框
            selection_surface = pygame.Surface((abs(x2 - x1), abs(y2 - y1)), pygame.SRCALPHA)
            selection_surface.fill((100, 100, 255, 50))  # 半透明蓝色
            self.screen.blit(selection_surface, (min(x1, x2), min(y1, y2)))
            
            # 绘制边框
            pygame.draw.rect(
                self.screen, Color.BLUE.value, 
                (min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)), 2
            )

    def draw_pause_indicator(self) -> None:
        size = 96
        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        points = [
            (size * 0.35, size * 0.24),
            (size * 0.35, size * 0.76),
            (size * 0.75, size * 0.50),
        ]
        shadow_points = [(x + 2, y + 2) for x, y in points]
        pygame.draw.polygon(surface, (0, 0, 0, 100), shadow_points)
        pygame.draw.polygon(surface, (0, 0, 0, 180), points)
        rect = surface.get_rect(center=(self.width // 2, self.height // 2))
        self.screen.blit(surface, rect)

    def queue_radio_emission(self, emission: RadioEmission) -> None:
        try:
            self.radio_emissions.append(emission)
        except ValueError:
            emissions = sorted(
                [*self.radio_emissions, emission],
                key=lambda item: item.start_time,
            )
            self.radio_emissions = RadioEmissionHandler(
                emissions,
                freq_ranges=self.config.freq_ranges,
            )

        flash_until = time.monotonic() + self.path_flash_duration
        for radio_path in self.radio_paths.get_endpoint_links(
            emission.from_uid,
            emission.freq_band,
        ):
            self.path_flash_until[radio_path.key] = flash_until
        self.dirty = True

    def get_path_activity(self, radio_path: RadioPath) -> float:
        now = time.monotonic()
        flash_until = self.path_flash_until.get(radio_path.key)
        if flash_until is None:
            return 0.0
        activity = (flash_until - now) / self.path_flash_duration
        if activity <= 0:
            self.path_flash_until.pop(radio_path.key, None)
            return 0.0
        pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(now * 40.0))
        return min(1.0, activity * pulse)

    def has_active_path_flash(self) -> bool:
        now = time.monotonic()
        for key, flash_until in list(self.path_flash_until.items()):
            if flash_until > now:
                return True
            self.path_flash_until.pop(key, None)
        return False
        
    def render(self) -> None:
        """渲染一帧"""
        if not self.dirty and not self.has_active_path_flash():
            return
        
        # 清屏
        self.screen.fill(Color.WHITE.value)
        
        # 绘制等高线
        self.contour_shape.draw()
        # 绘制网格背景
        self.grid_shape.draw()

        # 绘制所有传播路径
        self.path_surface.fill((0, 0, 0, 0))
        for path_shape in self.path_shapes.values():
            try: path_shape.draw()
            except: pass
        self.screen.blit(self.path_surface, (0, 0))
        # 绘制所有单位
        for unit_shape in self.unit_shapes.values():
            try: unit_shape.draw()
            except Exception as e: logging.error(e)
        
        # 绘制选择框（如果正在拖拽）
        self.draw_selection_box()

        # 绘制UI元素
        self.draw_legend()
        self.draw_simulation_info()
        
        # 如果仿真已结束，显示结束信息
        if self.terminated:
            self.draw_termination_message()
        elif self.paused:
            self.draw_pause_indicator()
        
        # 更新显示
        self.dirty = False
        self.last_window_params = self.window_params
        pygame.display.update()
    
    def draw_termination_message(self) -> None:
        """绘制仿真结束信息"""
        if self.winner:
            winner_color = Color.RED if self.winner.value == "RED" else Color.BLUE
            winner_text = f"{self.winner.value} wins!"
            winner_surface = self.large_font.render(winner_text, True, winner_color.value)
            text_rect = winner_surface.get_rect(center=(self.width//2, self.height//2 - 50))
            self.screen.blit(winner_surface, text_rect)
        
        # 显示仿真时间
        time_text = f"Simulation Time: {self.time:.4f}s"
        time_surface = self.font.render(time_text, True, Color.BLACK.value)
        time_rect = time_surface.get_rect(center=(self.width//2, self.height//2))
        self.screen.blit(time_surface, time_rect)
        
        # 显示存活单位数量
        alive_units = len(self.alive_units)
        alive_text = f"Alive Units: {alive_units}"
        alive_surface = self.font.render(alive_text, True, Color.BLACK.value)
        alive_rect = alive_surface.get_rect(center=(self.width//2, self.height//2 + 30))
        self.screen.blit(alive_surface, alive_rect)
        
        # 提示信息
        hint_text = "Press ESC to exit"
        hint_surface = self.font.render(hint_text, True, Color.BLACK.value)
        hint_rect = hint_surface.get_rect(center=(self.width//2, self.height//2 + 60))
        self.screen.blit(hint_surface, hint_rect)

    def reflectAttributeValues(self, *args, **kwargs) -> None:
        super().reflectAttributeValues(*args, **kwargs)
        self.dirty = True

    def add_unit(self, data: UnitData):
        super().add_unit(data)
        self.unit_shapes[data.uid] = UnitShape(self, data)
        self.dirty = True

    def add_radio_path(self, data: RadioPath):
        super().add_radio_path(data)
        self.path_shapes[data.key] = PathShape(self, data)
        self.dirty = True

    def _rti_register(self) -> None:
        super()._rti_register()
        self.register_interaction(RadioEmission, publish=False, subscribe=True)
        self.bind_receive_interaction(RadioEmission, RadioEmission.on_receive)
    
    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        
        while not self.terminated and any(f.process.is_alive() for f in self.federates.values()):
            self.evoke_all_callbacks()
            if self.paused:
                time.sleep(1.0 / self.fps)
            else:
                if self.time_granted:
                    self.time_advance(self.time + self.config.update_interval, wait=False)
            
            running = self.handle_events()
            if not running: self.terminate()

            self.render()
            self.clock.tick(self.fps)
        pygame.quit()
