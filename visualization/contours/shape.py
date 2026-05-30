import logging
import math
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TYPE_CHECKING, Dict, List, Optional

import numpy as np
import pygame

from sim_env.geos import AsterGDEMQuerier, LLBBox
from visualization.utils import scroll_surface

from .tile import RASTER_TILE_SIZE, ContoursTile

if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

N_TILE_CACHE = 50


class ContoursShape:
    def __init__(self, visualizer: "PygameVisualizer") -> None:
        self.visualizer = visualizer
        self.surface = pygame.Surface(
            self.visualizer.screen.get_size(),
            pygame.SRCALPHA,
        )
        self.querier = AsterGDEMQuerier()
        self.tiles: Dict[LLBBox, ContoursTile] = {}
        self.tile_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="ContoursTile",
        )
        self.pending_tiles: Dict[LLBBox, Future[None]] = {}

    def _raster_scale(self) -> float:
        return 2.0 ** round(math.log2(max(1.0, self.visualizer.scale)))

    def _tile_size_degrees(self, raster_scale: float) -> float:
        return RASTER_TILE_SIZE / raster_scale

    def tile_areas(self, area: LLBBox) -> List[LLBBox]:
        """返回当前视野覆盖的 DEM tile 分块区域。"""
        areas: List[LLBBox] = []
        raster_scale = self._raster_scale()
        tile_size = self._tile_size_degrees(raster_scale)
        x_start = math.floor(area.lon_min / tile_size)
        x_end = math.ceil(area.lon_max / tile_size)
        y_start = math.floor(area.lat_min / tile_size)
        y_end = math.ceil(area.lat_max / tile_size)
        for x in range(x_start, x_end):
            for y in range(y_start, y_end):
                areas.append(LLBBox(
                    lon_min=round(x * tile_size, 10),
                    lon_max=round((x + 1) * tile_size, 10),
                    lat_min=round(y * tile_size, 10),
                    lat_max=round((y + 1) * tile_size, 10),
                ))
        return areas

    def add_tile(
        self,
        tile: ContoursTile,
        screen_area: LLBBox,
        visible_areas: Optional[set[LLBBox]] = None,
    ) -> None:
        """添加地图块"""
        min_cache_size = len(visible_areas) if visible_areas is not None else 0
        max_cache_size = max(N_TILE_CACHE, min_cache_size)
        if len(self.tiles) > max_cache_size:
            areas = [
                area for area in self.tiles.keys()
                if (
                    (visible_areas is None or area not in visible_areas) and
                    area not in self.pending_tiles
                )
            ]
            areas.sort(
                key=lambda area: (
                    self.tiles[area].has_contours == False,
                    np.linalg.norm(np.array(screen_area.center) - np.array(area.center)),
                )
            )
            while len(self.tiles) > max_cache_size and areas:
                del self.tiles[areas.pop()]
        self.tiles[tile.area] = tile

    def _submit_tile_render(self, tile: ContoursTile) -> None:
        future = self.tile_executor.submit(tile.render)
        self.pending_tiles[tile.area] = future
        future.add_done_callback(self._on_tile_render_done)

    def _on_tile_render_done(self, future: Future[None]) -> None:
        self.visualizer.zoom_dirty = True

    def shutdown(self) -> None:
        self.tile_executor.shutdown(wait=False, cancel_futures=True)

    def _collect_rendered_tiles(self) -> None:
        for area, future in list(self.pending_tiles.items()):
            if not future.done():
                continue
            try:
                future.result()
            except Exception:
                logging.exception("加载等高线瓦片失败: %s", area)
            self.pending_tiles.pop(area, None)

    def draw(self) -> None:
        """绘制等高线 (修复平移方向与拖影问题)"""
        self._collect_rendered_tiles()

        # 1. 静态检查
        if not self.visualizer.drag_dirty and not self.visualizer.zoom_dirty:
            self.visualizer.screen.blit(self.surface, (0, 0))
            return

        # 2. 判断渲染模式
        if self.visualizer.drag_dirty and not self.visualizer.zoom_dirty:
            # === 模式 A: 平移优化 (Scroll) ===
            dx = int(self.visualizer.dx)
            dy = int(self.visualizer.dy)
            if dx == 0 and dy == 0:
                preserved_rect = self.surface.get_rect()
                dirty_rects = []
            else:
                preserved_rect = scroll_surface(
                    self.surface,
                    dx,
                    dy,
                )
                dirty_rects = self._scroll_dirty_rects(dx, dy)
        else:
            # === 模式 B: 全量重绘 (Zoom 或 初始化) ===
            self.surface.fill((0, 0, 0, 0))
            preserved_rect = None
            dirty_rects = [self.surface.get_rect()]

        # 3. 绘制 Tile
        w, h = self.visualizer.screen.get_size()
        lon_min, lat_min = self.visualizer.screen_to_ll(0, h)
        lon_max, lat_max = self.visualizer.screen_to_ll(w, 0)
        current_screen_area = LLBBox(
            lon_min=lon_min,
            lon_max=lon_max,
            lat_min=lat_min,
            lat_max=lat_max,
        )
        visible_areas = self.tile_areas(current_screen_area)
        visible_area_set = set(visible_areas)
        for area in visible_areas:
            # 3.1 缓存管理
            if area not in self.tiles:
                tile = ContoursTile(self.querier, area, self._raster_scale())
                self.add_tile(tile, current_screen_area, visible_area_set)
                self._submit_tile_render(tile)
            tile = self.tiles[area]
            # 3.2 剔除优化 (Culling)
            tile_rect = self.visualizer.llbbox_to_rect(tile.area)
            if preserved_rect:
                if preserved_rect.contains(tile_rect):
                    continue
            for dirty_rect in dirty_rects:
                if tile_rect.colliderect(dirty_rect):
                    tile.draw(
                        self.surface,
                        self.visualizer,
                        current_screen_area,
                        dirty_rect,
                    )

        # 4. 更新状态
        self.visualizer.screen.blit(self.surface, (0, 0))

    def _scroll_dirty_rects(self, dx: int, dy: int) -> List[pygame.Rect]:
        w, h = self.surface.get_size()
        dirty_rects: List[pygame.Rect] = []
        dx = max(-w, min(w, dx))
        dy = max(-h, min(h, dy))

        if dx > 0:
            dirty_rects.append(pygame.Rect(0, 0, dx, h))
            x_min, x_max = dx, w
        elif dx < 0:
            dirty_rects.append(pygame.Rect(w + dx, 0, -dx, h))
            x_min, x_max = 0, w + dx
        else:
            x_min, x_max = 0, w

        if dy > 0 and x_max > x_min:
            dirty_rects.append(pygame.Rect(x_min, 0, x_max - x_min, dy))
        elif dy < 0 and x_max > x_min:
            dirty_rects.append(pygame.Rect(x_min, h + dy, x_max - x_min, -dy))

        return dirty_rects or [self.surface.get_rect()]
