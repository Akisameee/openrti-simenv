import pygame
from typing import Tuple, Optional

def blit_midleft(
    target: pygame.Surface,
    source: pygame.Surface,
    x: int,
    center_y: int,
) -> None:
    rect = source.get_rect(midleft=(x, center_y))
    target.blit(source, rect)

def blit_midtop(
    target: pygame.Surface,
    source: pygame.Surface,
    center_x: int,
    y: int,
) -> None:
    rect = source.get_rect(midtop=(center_x, y))
    target.blit(source, rect)

def blit_topright(
    target: pygame.Surface,
    source: pygame.Surface,
    right: int,
    y: int,
) -> None:
    rect = source.get_rect(topright=(right, y))
    target.blit(source, rect)

def scroll_surface(
    surface: pygame.Surface,
    dx: int,
    dy: int
) -> Optional[pygame.Rect]:
    """滚动画布"""
    surface.scroll(dx, dy)
    w, h = surface.get_size()
    preserved_rect = None
    if dx > 0: # 图像向右移，清除左边新进来的区域
        surface.fill((0, 0, 0, 0), (0, 0, dx, h))
    elif dx < 0: # 图像向左移，清除右边新进来的区域
        surface.fill((0, 0, 0, 0), (w + dx, 0, -dx, h))
    if dy > 0: # 图像向下移，清除上边
        surface.fill((0, 0, 0, 0), (0, 0, w, dy))
    elif dy < 0: # 图像向上移，清除下边
        surface.fill((0, 0, 0, 0), (0, h + dy, w, -dy))
    # 计算保留区域 (在这个区域内的 Tile 不需要重画)
    safe_x = dx if dx > 0 else 0
    safe_y = dy if dy > 0 else 0
    safe_w = w - abs(dx)
    safe_h = h - abs(dy)
    if safe_w > 0 and safe_h > 0:
        preserved_rect = pygame.Rect(safe_x, safe_y, safe_w, safe_h)
    else:
        # 滚动过远
        surface.fill((0, 0, 0, 0))
        preserved_rect = None
    return preserved_rect
