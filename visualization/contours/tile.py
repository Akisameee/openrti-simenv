import hashlib
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Tuple
if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

import numpy as np
import pygame
from contourpy import FillType, contour_generator
from numpy.typing import NDArray

from sim_env.geos import AsterGDEMQuerier, LLBBox

RASTER_TILE_SIZE = 512
CONTOUR_CACHE_VERSION = 4
CONTOUR_CACHE_DIR = Path(__file__).resolve().parent / ".cache"


@dataclass
class ContourFillData:
    """等高线填充区域"""
    lower_level: float
    upper_level: float
    bbox: Tuple[float, float, float, float]
    verts: NDArray[np.float64]
    offsets: NDArray[np.uint32]


class ContoursTile:
    _contour_cache: dict[
        Tuple[float, float, float, float, float, float],
        Tuple[ContourFillData, ...],
    ] = {}

    def __init__(
        self,
        querier: AsterGDEMQuerier,
        area: LLBBox,
        raster_scale: float,
        elev_interval: float = 200.0,
        grid_resolution: float = 0.01,
    ) -> None:
        self.querier = querier
        self.area = area
        self.raster_scale = raster_scale
        self.elev_interval = elev_interval
        self.grid_resolution = grid_resolution

        self.contour_fills: List[ContourFillData] = []

        self.has_contours = False
        self._raster_surface: Optional[pygame.Surface] = None
        self._screen_surface_cache: Optional[pygame.Surface] = None
        self._screen_surface_cache_key: Optional[Tuple[float, int, int]] = None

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
        contour_fills: Tuple[ContourFillData, ...],
    ) -> None:
        self._contour_cache[self._cache_key] = contour_fills

    def _invalidate_surface_cache(self) -> None:
        self._raster_surface = None
        self._screen_surface_cache = None
        self._screen_surface_cache_key = None

    @property
    def _cache_path(self) -> Path:
        cache_key = "|".join(f"{value:.8f}" for value in self._cache_key)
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

            fill_lowers: NDArray[np.float64] = data["fill_lowers"]
            fill_uppers: NDArray[np.float64] = data["fill_uppers"]
            fill_bboxes: NDArray[np.float64] = data["fill_bboxes"]
            fill_vert_offsets: NDArray[np.int64] = data["fill_vert_offsets"]
            fill_offset_offsets: NDArray[np.int64] = data["fill_offset_offsets"]
            fill_offsets: NDArray[np.uint32] = data["fill_offsets"]
            fill_verts: NDArray[np.float64] = data["fill_verts"]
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
        contour_fills: Tuple[ContourFillData, ...],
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
        elev_grid: NDArray,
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
        if self.load_cached():
            return

        if not self.querier.check_avaliable(self.area):
            contour_fills = ()
            self._cache_fills(contour_fills)
            self._save_file_cached_fills(contour_fills)
            return

        lon_min, lon_max = self.area.lon_min, self.area.lon_max
        lat_min, lat_max = self.area.lat_min, self.area.lat_max
        n_lon = max(2, math.ceil((lon_max - lon_min) / self.grid_resolution) + 1)
        n_lat = max(2, math.ceil((lat_max - lat_min) / self.grid_resolution) + 1)
        lon_coords = np.linspace(lon_min, lon_max, n_lon)
        lat_coords = np.linspace(lat_min, lat_max, n_lat)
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

    def load_cached(self) -> bool:
        """加载已有缓存，不触发 DEM 查询和等高线生成。"""
        cached_fills = self._get_cached_fills()
        if cached_fills is None:
            cached_fills = self._load_file_cached_fills()
            if cached_fills is not None:
                self._cache_fills(cached_fills)
        if cached_fills is not None:
            self.contour_fills = list(cached_fills)
            self.has_contours = bool(self.contour_fills)
            self._invalidate_surface_cache()
            return True
        return False

    def _draw_fills(
        self,
        surface: pygame.Surface,
        origin: Tuple[float, float],
        scale: float,
        contour_fills: List[ContourFillData],
        visible_area: Optional[LLBBox] = None,
    ) -> None:
        origin_x, origin_y = origin
        if visible_area is not None:
            v_xmin, v_xmax = visible_area.lon_min, visible_area.lon_max
            v_ymin, v_ymax = visible_area.lat_min, visible_area.lat_max

        for fill in contour_fills:
            if visible_area is not None:
                b_xmin, b_ymin, b_xmax, b_ymax = fill.bbox
                if (
                    b_xmax < v_xmin or b_xmin > v_xmax or
                    b_ymax < v_ymin or b_ymin > v_ymax
                ):
                    continue

            points = np.zeros_like(fill.verts)
            points[:, 0] = origin_x + (fill.verts[:, 0] - self.area.lon_min) * scale
            points[:, 1] = origin_y + (self.area.lat_max - fill.verts[:, 1]) * scale
            gray = min(max(255 - int(5 * fill.upper_level / self.elev_interval), 0), 255)
            for i in range(len(fill.offsets) - 1):
                start = int(fill.offsets[i])
                end = int(fill.offsets[i + 1])
                if end - start > 2:
                    pygame.draw.polygon(surface, (gray, gray, gray), points[start:end].tolist())

    def _get_raster_surface(self) -> Optional[pygame.Surface]:
        if self._raster_surface is not None:
            return self._raster_surface
        if not self.contour_fills:
            return None

        width = max(1, round((self.area.lon_max - self.area.lon_min) * self.raster_scale))
        height = max(1, round((self.area.lat_max - self.area.lat_min) * self.raster_scale))
        raster_surface = pygame.Surface((width, height), pygame.SRCALPHA)
        self._draw_fills(raster_surface, (0, 0), self.raster_scale, self.contour_fills)
        self._raster_surface = raster_surface
        return raster_surface

    def _get_screen_surface(
        self,
        scale: float,
        tile_size: Tuple[int, int],
    ) -> Optional[pygame.Surface]:
        raster_surface = self._get_raster_surface()
        if raster_surface is None:
            return None
        if raster_surface.get_size() == tile_size:
            return raster_surface

        cache_key = (scale, tile_size[0], tile_size[1])
        if self._screen_surface_cache_key == cache_key and self._screen_surface_cache is not None:
            return self._screen_surface_cache

        screen_surface = pygame.transform.smoothscale(raster_surface, tile_size)
        self._screen_surface_cache = screen_surface
        self._screen_surface_cache_key = cache_key
        return screen_surface

    def draw(
        self,
        surface: pygame.Surface,
        visualizer: "PygameVisualizer",
        visible_area: LLBBox,
        clip_rect: Optional[pygame.Rect] = None,
    ) -> None:
        """在 surface 上绘制等高线"""
        if not self.has_contours:
            return

        if not self.contour_fills:
            return

        scale = visualizer.scale
        tile_rect = self.screen_rect(visualizer)
        screen_rect = surface.get_rect()
        visible_rect = tile_rect.clip(screen_rect)
        if clip_rect is not None:
            visible_rect = visible_rect.clip(clip_rect)
        if visible_rect.width <= 0 or visible_rect.height <= 0:
            return

        screen_surface = self._get_screen_surface(scale, tile_rect.size)
        if screen_surface is None:
            return

        source_rect = visible_rect.move(-tile_rect.left, -tile_rect.top)
        surface.blit(screen_surface, visible_rect, source_rect)

    def screen_rect(self, visualizer: "PygameVisualizer") -> pygame.Rect:
        scale = visualizer.scale
        left = (self.area.lon_min - visualizer.center.lon) * scale + visualizer.offset_x
        right = (self.area.lon_max - visualizer.center.lon) * scale + visualizer.offset_x
        top = -(self.area.lat_max - visualizer.center.lat) * scale + visualizer.offset_y
        bottom = -(self.area.lat_min - visualizer.center.lat) * scale + visualizer.offset_y

        x = math.floor(left)
        y = math.floor(top)
        width = max(1, math.ceil(right) - x)
        height = max(1, math.ceil(bottom) - y)
        return pygame.Rect(x, y, width, height)
