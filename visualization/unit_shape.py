from typing import TYPE_CHECKING, Tuple
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from visualization.common import *
from sim_env.units.common import UnitData

class UnitShape:

    def __init__(self, visualizer: 'PygameVisualizer', unit_data: UnitData = None):
        self.visualizer = visualizer
        self.unit_data = unit_data
        self.size = 6
        shape_cls = UNIT_SHAPES[unit_data.type] if unit_data else CircleShape
        self.shape = shape_cls(self.size, self.color)

    @property
    def color(self) -> Color:
        if not self.unit_data:
            return Color.Black
        if self.unit_data.alive:
            return TEAM_COLORS[self.unit_data.team]
        else:
            return Color.Gray

    @classmethod
    def after_reflect_init(cls, visualizer: 'PygameVisualizer', unit_data: UnitData) -> None:
        visualizer.unit_shapes[unit_data.uid] = cls(visualizer, unit_data)

    @staticmethod
    def after_remove(visualizer: 'PygameVisualizer', unit_data: UnitData) -> None:
        visualizer.unit_shapes.pop(unit_data.uid, None)

    def position_to_screen(self, posture: Position) -> Tuple[int, int]:
        return self.visualizer.position_to_screen(posture)

    def draw_shape(
        self,
        surface: pygame.Surface,
        screen_pos: Tuple[int, int]
    ):
        self.shape.set_color(self.color)
        self.shape.draw(surface, screen_pos)
        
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
            surface, Color.Black.value,
            (screen_x, screen_y), (end_x, end_y), 2
        )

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
                surface, self.color.with_opacity(0.5),
                screen_pos, waypoint_screen_pos, 2
            )
            if self.unit_data.target:
                target_screen_pos = self.position_to_screen(self.unit_data.target)
                if target_screen_pos != waypoint_screen_pos:
                    draw_dashed_line(
                        surface, self.color.with_opacity(0.3),
                        screen_pos, target_screen_pos
                    )
        
    def draw(self):
        unit_screen_pos = self.position_to_screen(self.unit_data.pose)
        self.draw_shape(self.visualizer.screen, unit_screen_pos)
        if self.unit_data.alive:
            self.draw_yaw(self.visualizer.screen, unit_screen_pos)
            # if self.unit_data.type != UnitType.Jam:
            #     self.draw_range(self.visualizer.screen, unit_screen_pos)
            if self.unit_data in self.visualizer.selected_units:
                self.draw_selected(self.visualizer.screen, unit_screen_pos)
