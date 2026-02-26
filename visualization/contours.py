import matplotlib.pyplot as plt
import pygame
import math
import numpy as np
import threading
from pydantic import BaseModel, Field
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Tuple, List, Dict, Literal, Callable
from numpy.typing import NDArray

from sim_env.geos import AsterGDEMQuerier, LLBBox
from visualization.utils import *

if TYPE_CHECKING:
    from visualization.visualizer import PygameVisualizer

plt.switch_backend('Agg')

N_TILE_CACHE = 50
N_CHUNK = 2

class ContourPathData(BaseModel):
    """等高线路径"""
    area: LLBBox
    level: float
    bbox: Tuple[float, float, float, float]
    verts: List[Tuple[float, float]]
    # 按照 verts 顺序路径哪边更高
    higher_side: Optional[Literal["left", "right"]] = Field(default=None)
    closing_verts: List[Tuple[float, float]] = Field(default_factory=list)
    
    @property
    def closed(self) -> bool:
        """路径是否封闭"""
        if not self.verts:
            return False
        verts = self.verts + self.closing_verts
        return math.isclose(verts[0][0], verts[-1][0], abs_tol=1e-6) and \
            math.isclose(verts[0][1], verts[-1][1], abs_tol=1e-6)
    
    # def __post_init__(self) -> None:
    #     """尝试闭合路径"""
    #     if not self.closed:
    #         self.closing_verts = self._close_path_with_boundary()
    #     else:
    #         self.closing_verts = []

    def _boundary(self, vert: Tuple[float, float]) -> int:
        if math.isclose(vert[0], self.area.lon_min, abs_tol=1e-6):
            return 0 # 左边界
        elif math.isclose(vert[0], self.area.lon_max, abs_tol=1e-6):
            return 1 # 右边界
        elif math.isclose(vert[1], self.area.lat_min, abs_tol=1e-6):
            return 2 # 下边界
        elif math.isclose(vert[1], self.area.lat_max, abs_tol=1e-6):
            return 3 # 上边界
        return -1 # 不在边界上

    def _close_path_with_boundary(self) -> List[Tuple[float, float]]:
        """
        对于开放路径，通过沿 BBox 边界添加角点/点，将路径封闭成一个多边形。
        新的路径为 verts[0] -> ... -> verts[-1] -> [closing_verts] -> verts[0]
        """
        if self.closed or not self.verts:
            return []

        start_vert = self.verts[0]
        end_vert = self.verts[-1]
        
        # 边界编号: 0:左, 1:右, 2:下, 3:上, -1:不在边界
        start_boundary = self._boundary(start_vert)
        end_boundary = self._boundary(end_vert)

        if start_boundary == -1 or end_boundary == -1:
            return []
        
        # BBox 角点的顺时针序列（从左上角 UL 开始）
        # 边界 0 (左) 在 UL-LL 之间
        # 边界 2 (下) 在 LL-LR 之间
        # 边界 1 (右) 在 LR-UR 之间
        # 边界 3 (上) 在 UR-UL 之间
        # ----------------------------------------------------
        # 顺时针角点序列（从终点所在的边界开始，向起点所在的边界移动）
        # 顺时针: UL(0) -> LL(1) -> LR(2) -> UR(3) -> UL(0)
        cw_corners = [
            (self.area.lon_min, self.area.lat_max),
            (self.area.lon_min, self.area.lat_min),
            (self.area.lon_max, self.area.lat_min),
            (self.area.lon_max, self.area.lat_max)
        ]
        
        # 边界到下一个顺时针角点的索引（在 cw_corners 列表中的索引）
        # end_boundary: 路径终点在哪个边界上
        # next_corner_index: 从该边界继续顺时针行走，遇到的第一个角点
        boundary_to_next_corner_index = {
            0: 1, # 左边界 (UL -> LL) -> 下一个角点是 LL (索引 1)
            2: 2, # 下边界 (LL -> LR) -> 下一个角点是 LR (索引 2)
            1: 3, # 右边界 (LR -> UR) -> 下一个角点是 UR (索引 3)
            3: 0, # 上边界 (UR -> UL) -> 下一个角点是 UL (索引 0)
        }

        # 如果起点和终点在同一条边上 (开放路径)，则无需添加角点，直接连接
        if start_boundary == end_boundary:
             return [] # 闭合线段就是 verts[-1] 到 verts[0]

        # 从 verts[-1] (end_boundary) 开始，顺时针添加角点，直到到达 verts[0] (start_boundary)

        closing_verts = []
        current_corner_index = boundary_to_next_corner_index[end_boundary]
        target_corner_index = boundary_to_next_corner_index[start_boundary] # 到达此角点前停止

        # 循环添加角点
        # 我们从 `current_corner_index` 开始，到 `target_corner_index` 的前一个角点结束
        while current_corner_index != target_corner_index:
            closing_verts.append(cw_corners[current_corner_index])
            current_corner_index = (current_corner_index + 1) % 4
            
        return closing_verts

class ContoursTile:
    
    def __init__(
        self,
        querier: AsterGDEMQuerier,
        area: LLBBox,
        render_callback: Callable,
        elev_interval: float = 200.0,
        grid_resolution: float = 0.01
    ) -> None:
        self.querier = querier
        self.area = area
        self.render_callback = render_callback
        self.elev_interval = elev_interval
        self.grid_resolution = grid_resolution
        
        self.contour_paths: List[ContourPathData] = []
        
        self.has_contours = False
        self._lock = threading.RLock()

    def _get_higher_side(self, segment: NDArray) -> Literal["left", "right"]:
        # 1. 选择路径上的第一个线段
        P1 = segment[0]
        P2 = segment[1]
        
        # 2. 计算切线方向向量 T = P2 - P1
        Tx = P2[0] - P1[0]
        Ty = P2[1] - P1[1]
        
        # 3. 计算左法线向量 N_left = (-Ty, Tx)
        Nx = -Ty
        Ny = Tx
        
        # 归一化法线向量，并设置小的偏移距离 (比如半个网格分辨率)
        norm = np.sqrt(Nx**2 + Ny**2)
        if norm == 0:
                return "left" # 路径太短，无法判断，返回默认
        
        # 偏移距离，应小于网格间距，但足够大以避免浮点误差
        # 使用 self.grid_resolution 的一小部分
        delta = self.grid_resolution * 0.1 
        
        Nx_norm = Nx / norm * delta
        Ny_norm = Ny / norm * delta

        # 4. 计算左右两侧的查询点
        # P_center (等高线上的点，使用 P1 即可)
        P_center_lon, P_center_lat = P1[0], P1[1]

        # P_left = P_center + N_left
        P_left_lon, P_left_lat = P_center_lon + Nx_norm, P_center_lat + Ny_norm

        # P_right = P_center - N_left (即 N_right)
        P_right_lon, P_right_lat = P_center_lon - Nx_norm, P_center_lat - Ny_norm
        
        # 5. 查询左右两侧的高程
        # 需要一个 interpolate_elevation 函数来查询高程
        # 这里调用上面定义的假想函数（需要确保其可访问）
        E_left = self.querier.query_point(P_left_lon, P_left_lat)
        E_right = self.querier.query_point(P_right_lon, P_right_lat)

        # 6. 比较高程
        if np.isnan(E_left) and np.isnan(E_right):
                # 如果两侧都在网格外或无效，返回默认
                return "left" 
        elif np.isnan(E_left):
                # 左侧无效，右侧有效，判断右侧和等高线高程
                # E_level = segment.level, 但 segment 里没有 level 信息
                # 假设等高线通常从低处到高处绘制，且大部分等高线不会与 NaN 区域相邻，
                # 这种极端情况直接返回一个默认值。
                return "right"
        elif np.isnan(E_right):
                return "left"
        elif E_left > E_right:
            return "left"
        elif E_right > E_left:
            return "right"
        else:
            # 相同高程，理论上不应该发生，返回默认
            return "left"
        
    def _extract_contour_paths(
        self,
        lon_grid: NDArray,
        lat_grid: NDArray,
        elev_grid: NDArray
    ) -> None:
        """计算等高线并提取路径和包围盒"""
        fig, ax = plt.subplots()
        valid_elev = elev_grid[~np.isnan(elev_grid)]
        
        if len(valid_elev) > 0:
            elev_min = np.floor(valid_elev.min() / self.elev_interval) * self.elev_interval
            elev_max = np.ceil(valid_elev.max() / self.elev_interval) * self.elev_interval
            levels = np.arange(elev_min, elev_max + self.elev_interval, self.elev_interval)

            if len(levels) > 0:
                cs = ax.contour(
                    lon_grid, lat_grid, elev_grid,
                    levels=levels
                )
                # 获取数据
                for level, level_segments in zip(cs.levels, cs.allsegs):
                    for segment in level_segments:
                        if len(segment) > 2:
                            min_vals = np.min(segment, axis=0)
                            max_vals = np.max(segment, axis=0)
                            path = ContourPathData(
                                area=self.area,
                                level=float(level),
                                bbox=(min_vals[0], min_vals[1], max_vals[0], max_vals[1]),
                                verts=segment.tolist(),
                                # higher_side=self._get_higher_side(segment),
                            )
                            with self._lock:
                                self.contour_paths.append(path)
                                self.contour_paths.sort(key=lambda x: x.level)
                                self.has_contours = True
                            self.render_callback()
        plt.close(fig)

    def render(self) -> None:
        """后台线程调用的数据生成函数"""
        if not self.querier.check_avaliable(self.area):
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

        self._extract_contour_paths(lon_grid, lat_grid, elev_grid)
        self.render_callback()

    def draw(
        self, 
        surface: pygame.Surface, 
        visualizer: 'PygameVisualizer', 
        visible_area: LLBBox
    ) -> None:
        """在 surface 上绘制等高线"""
        with self._lock:
            if not self.has_contours:
                return
        
        tile_screen_x, tile_screen_y = visualizer.ll_to_screen(self.area.lon_min, self.area.lat_max)
        scale = visualizer.scale

        # 确定要显示的等高线间隔
        elev_interval = self.elev_interval
        scaling_ratio = 5000 / visualizer.scale
        scaling_ratio = max(scaling_ratio, 1.0)
        elev_interval *= (2 ** math.floor(math.log2(scaling_ratio)))

        v_xmin, v_xmax = visible_area.lon_min, visible_area.lon_max
        v_ymin, v_ymax = visible_area.lat_min, visible_area.lat_max

        # 遍历所有 ContourPathData 实例
        with self._lock:
            contour_paths = self.contour_paths.copy()
        for path in contour_paths:
            if round(path.level - self.elev_interval) % elev_interval != 0:
                continue

            b_xmin, b_ymin, b_xmax, b_ymax = path.bbox
            # 检查 AABB 是否相交 (地理坐标系)
            if (b_xmax < v_xmin or b_xmin > v_xmax or 
                b_ymax < v_ymin or b_ymin > v_ymax):
                continue 
                
            path_verts = path.verts + path.closing_verts
            path_verts = np.array(path_verts) 
            
            # 预分配/转换数组
            points = np.zeros_like(path_verts)
            points[:, 0] = tile_screen_x + (path_verts[:, 0] - self.area.lon_min) * scale
            points[:, 1] = tile_screen_y + (self.area.lat_max - path_verts[:, 1]) * scale
            point_list = points.tolist()

            if path.closed and len(point_list) > 2:
                pygame.draw.polygon(surface, (0, 0, 0, min(10 * path.level / self.elev_interval, 255)), point_list)
            if len(point_list) - len(path.closing_verts) > 1:
                pygame.draw.lines(surface, (0, 0, 0, 200), False, point_list[:len(path.verts)], 1)

class ContoursShape:
    def __init__(self, visualizer: 'PygameVisualizer') -> None:
        self.visualizer = visualizer
        self.surface = pygame.Surface(
            self.visualizer.screen.get_size(),
            pygame.SRCALPHA
        )
        self.querier = AsterGDEMQuerier()
        self.tiles: Dict[LLBBox, ContoursTile] = {}
        self._tiles_lock = threading.RLock()
        self.dirty = True
        self.executor = ThreadPoolExecutor(max_workers=1)

        self.last_offsets: Tuple[int, int] = None

    def chunk_area(self, area: LLBBox) -> List[LLBBox]:
        """将一个区域切分为 N_CHUNK * N_CHUNK 个子区域"""
        chunked_areas: List[LLBBox] = []
        chunk_size = 1.0 / N_CHUNK
        x_start_tile_lon = math.floor(area.lon_min)
        y_start_tile_lat = math.floor(area.lat_min)
        x_end_tile_lon = math.ceil(area.lon_max)
        y_end_tile_lat = math.ceil(area.lat_max)
        for base_lon in range(int(x_start_tile_lon), int(x_end_tile_lon)):
            for base_lat in range(int(y_start_tile_lat), int(y_end_tile_lat)):
                for i in range(N_CHUNK):
                    for j in range(N_CHUNK):
                        chunked_areas.append(LLBBox(
                            lon_min=base_lon + i * chunk_size,
                            lon_max=base_lon + (i + 1) * chunk_size,
                            lat_min=base_lat + j * chunk_size,
                            lat_max=base_lat + (j + 1) * chunk_size
                        ))
        return chunked_areas
    
    def add_tile(self, tile: ContoursTile, screen_area: LLBBox) -> None:
        """添加地图块"""
        with self._tiles_lock:
            if len(self.tiles) > N_TILE_CACHE:
                areas = list(self.tiles.keys())
                areas.sort(
                    key=lambda area: (
                        self.tiles[area].has_contours == False,
                        np.linalg.norm(np.array(screen_area.center) - np.array(area.center))
                    )
                )
                while len(self.tiles) > N_TILE_CACHE:
                    del self.tiles[areas.pop()]
            self.tiles[tile.area] = tile
    
    def render_callback(self) -> None:
        self.dirty = True
        
    def draw(self) -> None:
        """绘制等高线 (修复平移方向与拖影问题)"""
        # 1. 静态检查
        if not self.visualizer.dirty and not self.dirty:
            self.visualizer.screen.blit(self.surface, (0, 0))
            return
        
        # 2. 判断渲染模式
        if not self.visualizer.zoom_dirty and not self.last_offsets:
            # === 模式 A: 平移优化 (Scroll) ===
            preserved_rect = scroll_surface(
                self.surface,
                self.visualizer.offset_x - self.last_offsets[0],
                self.visualizer.offset_y - self.last_offsets[1]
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
        chunked_areas = self.chunk_area(current_screen_area)
        for area in chunked_areas:
            # 3.1 缓存管理
            if area not in self.tiles:
                self.add_tile(
                    ContoursTile(self.querier, area, self.render_callback),
                    current_screen_area
                )
                self.executor.submit(self.tiles[area].render)
            tile = self.tiles[area]
            # 3.2 剔除优化 (Culling)
            if preserved_rect:
                if preserved_rect.contains(self.visualizer.llbbox_to_rect(tile.area)):
                    continue
            tile.draw(self.surface, self.visualizer, current_screen_area)

        # 4. 更新状态
        self.dirty = False
        self.last_offsets = (self.visualizer.offset_x, self.visualizer.offset_y)
        self.visualizer.screen.blit(self.surface, (0, 0))
        