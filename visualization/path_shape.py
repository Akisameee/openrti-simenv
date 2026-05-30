import math
import pygame
from typing import TYPE_CHECKING, Tuple, List
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

from sim_env.radios import RadioPath
from visualization.base import *

class PathShape:
    def __init__(self, visualizer: 'PygameVisualizer', link: RadioPath):
        self.visualizer = visualizer
        self.surface = self.visualizer.path_surface
        self.link = link
        self.from_unit = visualizer.unit_datas.uid_map[link.from_uid]
        self.to_unit = visualizer.unit_datas.uid_map[link.to_uid]
        self.color = TEAM_COLORS[self.from_unit.team]
        self.arrow = LineArrow(7, 30, 2, Color.BLACK)
        self.flash_until = 0.0
        self.is_networking_link = (
            self.link.freq_band ==
            self.visualizer.config.team_configs[self.from_unit.team].networking_freq_band
        )

    @classmethod
    def after_reflect_init(cls, visualizer: 'PygameVisualizer', radio_path: RadioPath) -> None:
        visualizer.path_shapes[radio_path.key] = cls(visualizer, radio_path)

    @staticmethod
    def after_remove(visualizer: 'PygameVisualizer', radio_path: RadioPath) -> None:
        visualizer.path_shapes.pop(radio_path.key, None)

    def flash(self, until: float) -> None:
        self.flash_until = max(self.flash_until, until)

    def get_activity(self) -> float:
        now = self.visualizer.time
        activity = (self.flash_until - now) / self.visualizer.path_flash_duration
        if activity <= 0:
            return 0.0
        pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(now * 40.0))
        return min(1.0, activity * pulse)

    def draw(self):
        screen_pos_from = self.visualizer.position_to_screen(self.from_unit.pose)
        screen_pos_to = self.visualizer.position_to_screen(self.to_unit.pose)
        activity = self.get_activity()
        if self.is_networking_link:
            opacity = 0.1 + 0.2 * activity
            pygame.draw.line(
                self.surface, Color.BLACK.with_opacity(opacity),
                screen_pos_from, screen_pos_to, 1
            )
        else:
            opacity = 0.3 + 0.6 * activity
            pygame.draw.line(
                self.surface, Color.BLACK.with_opacity(opacity),
                screen_pos_from, screen_pos_to, 2
            )
