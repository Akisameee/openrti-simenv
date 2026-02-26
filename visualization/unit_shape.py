from typing import TYPE_CHECKING, Tuple, List
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from visualization.base import *
from sim_env.units.base import UnitData

class UnitShape:

    def __init__(self, visualizer: 'PygameVisualizer', unit_data: UnitData = None):
        self.visualizer = visualizer
        self.unit_data = unit_data
        self.shape = UNIT_SHAPES[unit_data.type] if unit_data else ShapeType.CIRCLE
        self.size = 6
        self.points: List[Tuple[int, int]] = []

        self.range_shape = None
        if hasattr(self.unit_data, "range") and self.unit_data.range > 0:
            screen_x, screen_y = self.position_to_screen(self.unit_data.pose)
            range_x, range_y = self.visualizer.position_to_screen(
                Position.from_enu(
                    east=self.unit_data.pose.enu[0] + self.unit_data.range,
                    north=self.unit_data.pose.enu[1],
                    up=self.unit_data.pose.enu[2]
                )
            )
            range_screen = np.sqrt((range_x - screen_x) ** 2 + (range_y - screen_y) ** 2)
            self.range_screen_unscaled = range_screen / self.visualizer.scale
            if hasattr(self.unit_data, "range_width") and \
                self.unit_data.range_width > 0 and \
                self.unit_data.range_width < 2.0 * np.pi:
                self.range_shape = RangeFan(1, self.color, 0.3)
            else:
                self.range_shape = RangeCircle(1, self.color, 0.3)
        self.arrow = LineArrow(7, 30, 2, self.color)

    @property
    def color(self) -> Color:
        if not self.unit_data:
            return Color.BLACK
        if self.unit_data.alive:
            return TEAM_COLORS[self.unit_data.team]
        else:
            return Color.GRAY

    def position_to_screen(self, posture: Position) -> Tuple[int, int]:
        return self.visualizer.position_to_screen(posture)

    def draw_shape(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int]
    ):
        # 绘制单位形状
        screen_x, screen_y = screen_pos
        if self.shape == ShapeType.CIRCLE:
            pygame.draw.circle(
                surface, self.color.value,
                (screen_x, screen_y), self.size
            )
        elif self.shape == ShapeType.SQUARE:
            size = self.size / np.sqrt(2)
            pygame.draw.rect(
                surface, self.color.value,
                (screen_x - size, screen_y - size, size * 2, size * 2)
            )
        elif self.shape == ShapeType.TRIANGLE_UP:
            if not self.points:
                size = self.size
                self.points = [
                    (0, -size),
                    (-int(size / 2 * np.sqrt(3)), size // 2),
                    (int(size / 2 * np.sqrt(3)), size // 2)
                ]
            pygame.draw.polygon(
                surface, self.color.value,
                [(screen_x + point[0], screen_y + point[1]) for point in self.points]
            )
        elif self.shape == ShapeType.TRIANGLE_DOWN:
            if not self.points:
                size = self.size
                self.points = [
                    (0, size),
                    (-int(size / 2 * np.sqrt(3)), -size // 2),
                    (int(size / 2 * np.sqrt(3)), -size // 2)
                ]
            pygame.draw.polygon(
                surface, self.color.value,
                [(screen_x + point[0], screen_y + point[1]) for point in self.points]
            )
        elif self.shape == ShapeType.DIAMOND:
            if not self.points:
                size = self.size
                self.points = [
                    (0, -size),
                    (size, 0),
                    (0, size),
                    (-size, 0)
                ]
            pygame.draw.polygon(
                surface, self.color.value,
                [(screen_x + point[0], screen_y + point[1]) for point in self.points]
            )
        elif self.shape == ShapeType.STAR:
            if not self.points:
                outer_radius = self.size
                inner_radius = self.size * 0.4
                for i in range(10):
                    angle = math.pi / 2 - i * math.pi / 5
                    if i % 2 == 0:
                        # 外顶点
                        x = outer_radius * math.cos(angle)
                        y = -outer_radius * math.sin(angle)
                    else:
                        # 内顶点
                        x = inner_radius * math.cos(angle)
                        y = -inner_radius * math.sin(angle)
                    self.points.append((x, y))
            
            pygame.draw.polygon(
                surface, self.color.value,
                [(screen_x + point[0], screen_y + point[1]) for point in self.points]
            )
        else:
            raise ValueError("Invalid shape")
        
    def draw_yaw(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int]
    ):
        # 绘制方向指示器（基于偏航角）
        screen_x, screen_y = screen_pos
        arrow_length = self.size + 1
        azimuth = self.unit_data.pose.azimuth
        end_x = screen_x + arrow_length * math.cos(azimuth)
        end_y = screen_y - arrow_length * math.sin(azimuth)
        pygame.draw.line(
            surface, Color.BLACK.value,
            (screen_x, screen_y), (end_x, end_y), 2
        )
    
    def draw_name(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int]
    ):
        # 绘制单位ID和名称
        screen_x, screen_y = screen_pos
        name_color = Color.GRAY.value
        name_text = self.visualizer.small_font.render(f"{self.unit_data.name}", True, name_color)
        surface.blit(name_text, (screen_x + 10, screen_y - 10))

    # def draw_range(
    #     self,
    #     surface: pygame.Surface,
    #     screen_pos: Tuple[int, int],
    #     azimuth: float = None
    # ):
    #     # 绘制范围
    #     if self.range_shape is None:
    #         return
    #     screen_x, screen_y = screen_pos
    #     azimuth = azimuth if azimuth is not None else self.unit_data.pose.azimuth
    #     radius = int(self.range_screen_unscaled * self.visualizer.scale)
    #     self.range_shape.draw(
    #         surface, (screen_x, screen_y),
    #         radius=radius,
    #         angle=self.unit_data.range_width if hasattr(self.unit_data, "range_width") else 0,
    #         azimuth=azimuth
    #     )
    #     if isinstance(self.unit_data, ReconUnit):
    #         target_x = screen_x + radius * np.cos(self.unit_data.scan_azimuth)
    #         target_y = screen_y - radius * np.sin(self.unit_data.scan_azimuth)
    #         pygame.draw.line(
    #             surface, self.range_shape.color,
    #             (screen_x, screen_y),
    #             (target_x, target_y),
    #             1
    #         )

    # def draw_records(
    #     self,
    #     surface: pygame.Surface,
    #     screen_pos: Tuple[int, int]
    # ):
    #     # 绘制行为记录
    #     for record in self.unit_data.records:
    #         if isinstance(record, (JamRecordSimple, StrikeRecord, ActiveReconRecord)):
    #             if hasattr(record, "from_uid"):
    #                 self.arrow.draw(surface, self.position_to_screen(record.position), screen_pos)
    #             elif hasattr(record, "to_uid"):
    #                 self.arrow.draw(surface, screen_pos, self.position_to_screen(record.position))
    #         elif isinstance(record, JamRecord):
    #             for jammer in self.unit_data.antenna_manager._jammers:
    #                 self.draw_range(surface, screen_pos, jammer.attitude.azimuth)


    def draw_selected(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int]
    ):
        # 绘制被选中效果
        pygame.draw.circle(
            surface, self.color.value,
            screen_pos, self.size + 3, 2
        )
        if self.unit_data.alive:
            waypoint_screen_pos = self.position_to_screen(self.unit_data.target)
            pygame.draw.line(
                surface, self.color.alpha(0.5),
                screen_pos, waypoint_screen_pos, 2
            )
            # if self.unit_data.current_route:
            #     if isinstance(self.unit_data.current_route, BaseRoute):
            #         target_screen_pos = self.position_to_screen(self.unit_data.current_route.target)
            #         if target_screen_pos != waypoint_screen_pos:
            #             draw_dashed_line(
            #                 surface, self.color.alpha(0.5),
            #                 screen_pos, target_screen_pos
            #             )
            #     elif isinstance(self.unit_data.current_route, RouteDeque):
            #         last_target_screen_pos = screen_pos
            #         for route in self.unit_data.current_route:
            #             if route.target:
            #                 target_screen_pos = self.position_to_screen(route.target)
            #                 if target_screen_pos != waypoint_screen_pos:
            #                     draw_dashed_line(
            #                         surface, self.color.alpha(0.5),
            #                         last_target_screen_pos, target_screen_pos
            #                     )
            #                 last_target_screen_pos = target_screen_pos
        
    def draw(self):
        unit_screen_pos = self.position_to_screen(self.unit_data.pose)
        self.draw_shape(self.visualizer.screen, unit_screen_pos)
        if self.unit_data.alive:
            self.draw_yaw(self.visualizer.screen, unit_screen_pos)
            # if self.unit_data.type != UnitType.JAM:
            #     self.draw_range(self.visualizer.screen, unit_screen_pos)
            if self.unit_data.uid in self.visualizer.selected_units:
                self.draw_selected(self.visualizer.screen, unit_screen_pos)
            # self.draw_records(self.visualizer.screen, unit_screen_pos)