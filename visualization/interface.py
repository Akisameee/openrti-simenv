from __future__ import annotations

import time
from typing import Tuple

import pygame

from visualization.common import Color


class InterfacePanel:
    def __init__(
        self,
        visualizer,
        width: int = 380,
        button_size: Tuple[int, int] = (72, 36),
    ) -> None:
        self.visualizer = visualizer
        self.width = width
        self.button_width, self.button_height = button_size
        self.padding = 16
        self.opened = False
        self.progress = 0.0
        self.dirty = True
        self.last_update_time = time.monotonic()

    @property
    def target_progress(self) -> float:
        return 1.0 if self.opened else 0.0

    @property
    def animating(self) -> bool:
        return abs(self.progress - self.target_progress) > 0.001

    @property
    def panel_rect(self) -> pygame.Rect:
        x = self.visualizer.width - int(self.width * self.progress)
        return pygame.Rect(x, 0, self.width, self.visualizer.height)

    @property
    def button_rect(self) -> pygame.Rect:
        return pygame.Rect(
            self.visualizer.width - self.button_width - self.padding,
            self.visualizer.height - self.button_height - self.padding,
            self.button_width,
            self.button_height,
        )

    def toggle(self) -> None:
        self.opened = not self.opened
        self.dirty = True

    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return False
        if self.button_rect.collidepoint(event.pos):
            self.toggle()
            return True
        if self.progress > 0.0 and self.panel_rect.collidepoint(event.pos):
            return True
        return False

    def update(self) -> None:
        now = time.monotonic()
        dt = now - self.last_update_time
        self.last_update_time = now
        target = self.target_progress
        if self.progress == target:
            return
        step = min(1.0, dt * 8.0)
        if self.progress < target:
            self.progress = min(target, self.progress + step)
        else:
            self.progress = max(target, self.progress - step)
        self.dirty = True

    def draw_button(self, surface: pygame.Surface) -> None:
        rect = self.button_rect
        shadow_rect = rect.move(2, 3)
        pygame.draw.rect(surface, (0, 0, 0, 80), shadow_rect, border_radius=6)
        pygame.draw.rect(surface, (35, 35, 35), rect, border_radius=6)
        pygame.draw.rect(surface, (255, 255, 255), rect, 1, border_radius=6)
        text = self.visualizer.font.render("API", True, Color.White.value)
        surface.blit(text, text.get_rect(center=rect.center))

    def draw_panel(self, surface: pygame.Surface) -> None:
        if self.progress <= 0.0:
            return
        rect = self.panel_rect
        panel = pygame.Surface((self.width, self.visualizer.height), pygame.SRCALPHA)
        panel.fill((245, 247, 250, 238))
        pygame.draw.line(panel, (170, 176, 184), (0, 0), (0, self.visualizer.height), 1)
        title = self.visualizer.font.render("Interfaces", True, Color.Black.value)
        panel.blit(title, (self.padding, self.padding))
        surface.blit(panel, rect.topleft)

    def draw(self, surface: pygame.Surface) -> None:
        self.draw_panel(surface)
        self.draw_button(surface)
        self.dirty = False
