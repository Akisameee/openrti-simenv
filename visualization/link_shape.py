import math
import pygame
from typing import TYPE_CHECKING, Tuple, List
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer
    
from sim_env.links import Link
from visualization.base import *

class LinkShape:
    def __init__(self, visualizer: 'PygameVisualizer', link: 'Link'):
        self.visualizer = visualizer
        self.radio_manager = visualizer.env.radio_manager
        self.link = link
        self.color = TEAM_COLORS[link.from_unit.team]
        self.arrow = LineArrow(7, 30, 2, Color.BLACK)

    def draw(self):
        screen_pos_from = self.visualizer.position_to_screen(self.link.from_unit.pose)
        screen_pos_to = self.visualizer.position_to_screen(self.link.to_unit.pose)
        
        records = self.radio_manager.records.query("lid", self.link.lid)
        if len(records) > 0:
            if records[-1].success:
                from_uid, to_uid = records[-1].from_uid, records[-1].to_uid
                from_screen_pos = screen_pos_from if from_uid == self.link.from_unit.uid else screen_pos_to
                to_screen_pos = screen_pos_to if to_uid == self.link.to_unit.uid else screen_pos_from
                self.arrow.draw(self.visualizer.screen, from_screen_pos, to_screen_pos)
            else:
                mid_x = (screen_pos_from[0] + screen_pos_to[0]) / 2
                mid_y = (screen_pos_from[1] + screen_pos_to[1]) / 2
                mid_point = (mid_x, mid_y)
                x_size = 5 # Adjust this value as needed
                pygame.draw.line(
                    self.visualizer.screen, Color.RED.value,
                    (mid_point[0] - x_size, mid_point[1] - x_size),
                    (mid_point[0] + x_size, mid_point[1] + x_size),
                    2
                )
                pygame.draw.line(
                    self.visualizer.screen, Color.RED.value,
                    (mid_point[0] + x_size, mid_point[1] - x_size),
                    (mid_point[0] - x_size, mid_point[1] + x_size),
                    2
                )
        else:
            # 绘制连接线
            pygame.draw.line(
                self.visualizer.screen, Color.BLACK.alpha(0.3),
                screen_pos_from, screen_pos_to, 2
            )