import pygame
import hashlib
import logging
import math
import numpy as np
from dataclasses import dataclass
from contourpy import FillType, contour_generator
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Tuple, List, Dict
from numpy.typing import NDArray

from sim_env.geos import AsterGDEMQuerier, LLBBox
from visualization.utils import *

if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

N_TILE_CACHE = 50
N_CHUNK = 2
CONTOUR_CACHE_VERSION = 4
CONTOUR_CACHE_DIR = Path("./visualization/.cache/contours")
MAX_TILE_SURFACE_PIXELS = 4_000_000

@dataclass
class ContourFillData:
    """等高线填充区域"""
    lower_level: float
    upper_level: float
    bbox: Tuple[float, float, float, float]
    verts: NDArray[np.float64]
    offsets: NDArray[np.uint32]

class ContoursTile:
    _contour_cache: Dict[
        Tuple[float, float, float, float, float, float],
        Tuple[ContourFillData, ...]
    ] = {}
    
    def __init__(
        self,
        querier: AsterGDEMQuerier,
        area: LLBBox,
        elev_interval: float = 200.0,
        grid_resolution: float = 0.01
    ) -> None:
        self.querier = querier
        self.area = area
        self.elev_interval = elev_interval
        self.grid_resolution = grid_resolution
        
        self.contour_fills: List[ContourFillData] = []
        
        self.has_contours = False
        self._surface_cache: Optional[pygame.Surface] = None
        self._surface_cache_key: Optional[Tuple[float, Tuple[int, int, int, int]]] = None

    @property
    def _cache_key(self) -> Tuple[float, float, float, float, float, float]:
        return (
            self.area.lon_min,
            self.area.lon_max,
            self.area.lat_min,
            self.area.lat_max,
            self.elev_interval,
            self.grid_resolution,
        )

    def _get_cached_fills(self) -> Optional[Tuple[ContourFillData, ...]]:
        return self._contour_cache.get(self._cache_key)

    def _cache_fills(
        self,
        contour_fills: Tuple[ContourFillData, ...]
    ) -> None:
        self._contour_cache[self._cache_key] = contour_fills

    def _invalidate_surface_cache(self) -> None:
        self._surface_cache = None
        self._surface_cache_key = None

    @property
    def _cache_path(self) -> Path:
        cache_key = "|".join(
            f"{value:.8f}" for value in self._cache_key
        )
        digest = hashlib.blake2b(cache_key.encode(), digest_size=16).hexdigest()
        return CONTOUR_CACHE_DIR / f"{digest}.npz"

    def _load_file_cached_fills(self) -> Optional[Tuple[ContourFillData, ...]]:
        cache_path = self._cache_path
        if not cache_path.exists():
            return None

        try:
            data = np.load(cache_path, allow_pickle=False)
            version = int(data["version"][0])
            if version != CONTOUR_CACHE_VERSION:
                return None

            fill_lowers = data["fill_lowers"]
            fill_uppers = data["fill_uppers"]
            fill_bboxes = data["fill_bboxes"]
            fill_vert_offsets = data["fill_vert_offsets"]
            fill_offset_offsets = data["fill_offset_offsets"]
            fill_offsets = data["fill_offsets"]
            fill_verts = data["fill_verts"]
            contour_fills = []
            for i, lower_level in enumerate(fill_lowers):
                vert_start = int(fill_vert_offsets[i])
                vert_end = int(fill_vert_offsets[i + 1])
                offset_start = int(fill_offset_offsets[i])
                offset_end = int(fill_offset_offsets[i + 1])
                contour_fills.append(ContourFillData(
                    lower_level=float(lower_level),
                    upper_level=float(fill_uppers[i]),
                    bbox=tuple(float(v) for v in fill_bboxes[i]),
                    verts=fill_verts[vert_start:vert_end].copy(),
                    offsets=fill_offsets[offset_start:offset_end].copy(),
                ))
            return tuple(contour_fills)
        except Exception:
            logging.exception("加载等高线缓存失败: %s", cache_path)
            return None

    def _save_file_cached_fills(
        self,
        contour_fills: Tuple[ContourFillData, ...]
    ) -> None:
        try:
            CONTOUR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            fill_lowers = np.array([fill.lower_level for fill in contour_fills], dtype=np.float64)
            fill_uppers = np.array([fill.upper_level for fill in contour_fills], dtype=np.float64)
            fill_bboxes = np.array([fill.bbox for fill in contour_fills], dtype=np.float64)
            fill_vert_offsets = np.zeros(len(contour_fills) + 1, dtype=np.int64)
            fill_offset_offsets = np.zeros(len(contour_fills) + 1, dtype=np.int64)
            for i, fill in enumerate(contour_fills):
                fill_vert_offsets[i + 1] = fill_vert_offsets[i] + len(fill.verts)
                fill_offset_offsets[i + 1] = fill_offset_offsets[i] + len(fill.offsets)
            if contour_fills:
                fill_verts = np.vstack([fill.verts for fill in contour_fills]).astype(np.float64)
                fill_offsets = np.concatenate([fill.offsets for fill in contour_fills]).astype(np.uint32)
            else:
                fill_verts = np.empty((0, 2), dtype=np.float64)
                fill_offsets = np.empty((0,), dtype=np.uint32)
                fill_bboxes = np.empty((0, 4), dtype=np.float64)

            np.savez(
                self._cache_path,
                version=np.array([CONTOUR_CACHE_VERSION], dtype=np.int64),
                fill_lowers=fill_lowers,
                fill_uppers=fill_uppers,
                fill_bboxes=fill_bboxes,
                fill_vert_offsets=fill_vert_offsets,
                fill_offset_offsets=fill_offset_offsets,
                fill_offsets=fill_offsets,
                fill_verts=fill_verts,
            )
        except Exception:
            logging.exception("保存等高线缓存失败: %s", self._cache_path)

    def _extract_fills(
        self,
        lon_coords: NDArray,
        lat_coords: NDArray,
        elev_grid: NDArray
    ) -> Tuple[ContourFillData, ...]:
        """计算等高线填充区域并提取包围盒。"""
        valid_elev = elev_grid[~np.isnan(elev_grid)]
        contour_fills: List[ContourFillData] = []
        
        if len(valid_elev) > 0:
            elev_min = np.floor(valid_elev.min() / self.elev_interval) * self.elev_interval
            elev_max = np.ceil(valid_elev.max() / self.elev_interval) * self.elev_interval
            levels = np.arange(elev_min, elev_max + self.elev_interval, self.elev_interval)

            if len(levels) > 0:
                generator = contour_generator(
                    x=lon_coords,
                    y=lat_coords,
                    z=np.ma.masked_invalid(elev_grid),
                    fill_type=FillType.OuterOffset,
                )

                for lower_level, upper_level in zip(levels[:-1], levels[1:]):
                    polygons, offsets = generator.filled(float(lower_level), float(upper_level))
                    for verts, polygon_offsets in zip(polygons, offsets):
                        if len(verts) > 2:
                            min_vals = np.min(verts, axis=0)
                            max_vals = np.max(verts, axis=0)
                            contour_fills.append(ContourFillData(
                                lower_level=float(lower_level),
                                upper_level=float(upper_level),
                                bbox=(min_vals[0], min_vals[1], max_vals[0], max_vals[1]),
                                verts=verts,
                                offsets=polygon_offsets,
                            ))

        contour_fills.sort(key=lambda fill: fill.upper_level)
        return tuple(contour_fills)

    def render(self) -> None:
        """加载或生成等高线数据。"""
        cached_fills = self._get_cached_fills()
        if cached_fills is None:
            cached_fills = self._load_file_cached_fills()
            if cached_fills is not None:
                self._cache_fills(cached_fills)
        if cached_fills is not None:
            self.contour_fills = list(cached_fills)
            self.has_contours = bool(self.contour_fills)
            self._invalidate_surface_cache()
            return

        if not self.querier.check_avaliable(self.area):
            contour_fills = ()
            self._cache_fills(contour_fills)
            self._save_file_cached_fills(contour_fills)
            return
        
        lon_min, lon_max = self.area.lon_min, self.area.lon_max
        lat_min, lat_max = self.area.lat_min, self.area.lat_max
        lon_coords = np.arange(lon_min, lon_max + 1e-6, self.grid_resolution)
        lat_coords = np.arange(lat_min, lat_max + 1e-6, self.grid_resolution)
        lon_grid, lat_grid = np.meshgrid(lon_coords, lat_coords)
        query_points = list(zip(lon_grid.flatten(), lat_grid.flatten()))

        elevations = self.querier.query_batch(query_points)
        elev_grid = np.array(elevations).reshape(lat_grid.shape)
        elev_grid[elev_grid == self.querier.default_val] = np.nan

        contour_fills = self._extract_fills(lon_coords, lat_coords, elev_grid)
        self._cache_fills(contour_fills)
        self._save_file_cached_fills(contour_fills)
        self.contour_fills = list(contour_fills)
        self.has_contours = bool(self.contour_fills)
        self._invalidate_surface_cache()

    def _draw_fills(
        self,
        surface: pygame.Surface,
        origin: Tuple[float, float],
        scale: float,
        contour_fills: List[ContourFillData],
        visible_area: Optional[LLBBox] = None
    ) -> None:
        origin_x, origin_y = origin
        if visible_area is not None:
            v_xmin, v_xmax = visible_area.lon_min, visible_area.lon_max
            v_ymin, v_ymax = visible_area.lat_min, visible_area.lat_max

        for fill in contour_fills:
            if visible_area is not None:
                b_xmin, b_ymin, b_xmax, b_ymax = fill.bbox
                if (b_xmax < v_xmin or b_xmin > v_xmax or
                    b_ymax < v_ymin or b_ymin > v_ymax):
                    continue

            points = np.zeros_like(fill.verts)
            points[:, 0] = origin_x + (fill.verts[:, 0] - self.area.lon_min) * scale
            points[:, 1] = origin_y + (self.area.lat_max - fill.verts[:, 1]) * scale
            color = (0, 0, 0, min(max(int(5 * fill.upper_level / self.elev_interval), 0), 255))
            for i in range(len(fill.offsets) - 1):
                start = int(fill.offsets[i])
                end = int(fill.offsets[i + 1])
                if end - start > 2:
                    pygame.draw.polygon(surface, color, points[start:end].tolist())

    def _build_surface_cache(
        self,
        screen_rect: pygame.Rect,
        tile_rect: pygame.Rect,
        scale: float,
        contour_fills: List[ContourFillData]
    ) -> Optional[Tuple[pygame.Surface, pygame.Rect]]:
        visible_rect = tile_rect.clip(screen_rect)
        if visible_rect.width <= 0 or visible_rect.height <= 0:
            return None
        if visible_rect.width * visible_rect.height > MAX_TILE_SURFACE_PIXELS:
            return None

        tile_surface = pygame.Surface(visible_rect.size, pygame.SRCALPHA)
        origin = (tile_rect.left - visible_rect.left, tile_rect.top - visible_rect.top)
        self._draw_fills(tile_surface, origin, scale, contour_fills)
        self._surface_cache = tile_surface
        self._surface_cache_key = (scale, visible_rect)
        return tile_surface, visible_rect

    def draw(
        self, 
        surface: pygame.Surface, 
        visualizer: 'PygameVisualizer', 
        visible_area: LLBBox
    ) -> None:
        """在 surface 上绘制等高线"""
        if not self.has_contours:
            return

        contour_fills = self.contour_fills
        cached_surface = self._surface_cache
        cached_key = self._surface_cache_key

        if not contour_fills:
            return

        tile_screen_x, tile_screen_y = visualizer.ll_to_screen(self.area.lon_min, self.area.lat_max)
        scale = visualizer.scale
        tile_width = max(1, math.ceil((self.area.lon_max - self.area.lon_min) * scale))
        tile_height = max(1, math.ceil((self.area.lat_max - self.area.lat_min) * scale))
        tile_rect = pygame.Rect(tile_screen_x, tile_screen_y, tile_width, tile_height)
        screen_rect = surface.get_rect()
        visible_rect = tile_rect.clip(screen_rect)
        if visible_rect.width <= 0 or visible_rect.height <= 0:
            return

        cache_key = (scale, visible_rect)
        if cached_key == cache_key and cached_surface is not None:
            surface.blit(cached_surface, visible_rect)
            return

        cached = self._build_surface_cache(screen_rect, tile_rect, scale, contour_fills)
        if cached is not None:
            cached_surface, visible_rect = cached
            surface.blit(cached_surface, visible_rect)
            return

        self._draw_fills(surface, (tile_screen_x, tile_screen_y), scale, contour_fills, visible_area)

class ContoursShape:
    def __init__(self, visualizer: 'PygameVisualizer') -> None:
        self.visualizer = visualizer
        self.surface = pygame.Surface(
            self.visualizer.screen.get_size(),
            pygame.SRCALPHA
        )
        self.querier = AsterGDEMQuerier()
        self.tiles: Dict[LLBBox, ContoursTile] = {}

    def tile_areas(self, area: LLBBox) -> List[LLBBox]:
        """返回当前视野覆盖的 DEM tile 分块区域。"""
        areas: List[LLBBox] = []
        chunk_size = 1.0 / N_CHUNK
        x_start_tile_lon = math.floor(area.lon_min)
        y_start_tile_lat = math.floor(area.lat_min)
        x_end_tile_lon = math.ceil(area.lon_max)
        y_end_tile_lat = math.ceil(area.lat_max)
        for base_lon in range(int(x_start_tile_lon), int(x_end_tile_lon)):
            for base_lat in range(int(y_start_tile_lat), int(y_end_tile_lat)):
                for i in range(N_CHUNK):
                    for j in range(N_CHUNK):
                        areas.append(LLBBox(
                            lon_min=base_lon + i * chunk_size,
                            lon_max=base_lon + (i + 1) * chunk_size,
                            lat_min=base_lat + j * chunk_size,
                            lat_max=base_lat + (j + 1) * chunk_size,
                        ))
        return areas
    
    def add_tile(
        self,
        tile: ContoursTile,
        screen_area: LLBBox,
        visible_areas: Optional[set[LLBBox]] = None
    ) -> None:
        """添加地图块"""
        min_cache_size = len(visible_areas) if visible_areas is not None else 0
        max_cache_size = max(N_TILE_CACHE, min_cache_size)
        if len(self.tiles) > max_cache_size:
            areas = [
                area for area in self.tiles.keys()
                if visible_areas is None or area not in visible_areas
            ]
            areas.sort(
                key=lambda area: (
                    self.tiles[area].has_contours == False,
                    np.linalg.norm(np.array(screen_area.center) - np.array(area.center))
                )
            )
            while len(self.tiles) > max_cache_size and areas:
                del self.tiles[areas.pop()]
        self.tiles[tile.area] = tile
    
    def draw(self) -> None:
        """绘制等高线 (修复平移方向与拖影问题)"""
        # 1. 静态检查
        if not self.visualizer.drag_dirty and not self.visualizer.zoom_dirty:
            self.visualizer.screen.blit(self.surface, (0, 0))
            return
        
        # 2. 判断渲染模式
        if self.visualizer.drag_dirty and not self.visualizer.zoom_dirty:
            # === 模式 A: 平移优化 (Scroll) ===
            preserved_rect = scroll_surface(
                self.surface,
                self.visualizer.dx,
                self.visualizer.dy
            )
        else:
            # === 模式 B: 全量重绘 (Zoom 或 初始化) ===
            self.surface.fill((0, 0, 0, 0))
            preserved_rect = None

        # 3. 绘制 Tile
        w, h = self.visualizer.screen.get_size()
        lon_min, lat_min = self.visualizer.screen_to_ll(0, h)
        lon_max, lat_max = self.visualizer.screen_to_ll(w, 0)
        current_screen_area = LLBBox(
            lon_min=lon_min, lon_max=lon_max,
            lat_min=lat_min, lat_max=lat_max
        )
        visible_areas = self.tile_areas(current_screen_area)
        visible_area_set = set(visible_areas)
        for area in visible_areas:
            # 3.1 缓存管理
            if area not in self.tiles:
                self.add_tile(
                    ContoursTile(self.querier, area),
                    current_screen_area,
                    visible_area_set
                )
                self.tiles[area].render()
            tile = self.tiles[area]
            # 3.2 剔除优化 (Culling)
            if preserved_rect:
                if preserved_rect.contains(self.visualizer.llbbox_to_rect(tile.area)):
                    continue
            tile.draw(self.surface, self.visualizer, current_screen_area)

        # 4. 更新状态
        self.visualizer.screen.blit(self.surface, (0, 0))
        
