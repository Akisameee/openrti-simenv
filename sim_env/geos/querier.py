import os
from pydantic import BaseModel, ConfigDict
from typing import List, Tuple, Optional, Dict, ClassVar
from collections import OrderedDict
import threading
from cachetools import LRUCache
from functools import lru_cache
import re
import numpy as np
from numpy.typing import NDArray
import rasterio
from rasterio.transform import Affine
from pyproj import Transformer

from sim_env.base import LLBBox
from .tiles import AsterGDEMTile


class AsterGDEMQuerier:
    
    def __init__(
        self,
        dem_dir: str = './sim_env/geos/aster_gdem_v3',
        default_val: float = 0.0,
    ):
        self.dem_dir = dem_dir
        self.default_val = default_val
        self._point_cache: LRUCache = LRUCache(maxsize=1e6)
    
    @staticmethod
    @lru_cache(maxsize=128)
    def _lonlat_to_tile_name(lon_deg: int, lat_deg: int) -> str:
        lon_prefix = "E" if lon_deg >= 0 else "W"
        lat_prefix = "N" if lat_deg >= 0 else "S"
        return (
            f"ASTGTMV003_"
            f"{lat_prefix}{abs(lat_deg):02d}"
            f"{lon_prefix}{abs(lon_deg):03d}_dem.tif"
        )
    
    def _get_point_cache(self, key: Tuple[float, float]) -> Optional[float]:
        if key in self._point_cache:
            return self._point_cache[key]
        return None

    def _cache_point(self, key: Tuple[float, float], value: float) -> None:
        self._point_cache[key] = value
    
    def _get_tile(self, tile_name: str) -> Optional[AsterGDEMTile]:
        tile_path = os.path.join(self.dem_dir, tile_name)
        return AsterGDEMTile.from_path(tile_path)

    def query_point(self, lon: float, lat: float) -> float:
        key = (round(lon, 6), round(lat, 6))

        cached = self._get_point_cache(key)
        if cached is not None:
            return cached

        tile_name = self._lonlat_to_tile_name(int(lon), int(lat))
        tile = self._get_tile(tile_name)

        if tile is None:
            self._cache_point(key, self.default_val)
            return self.default_val

        result = tile.sample(lon, lat, self.default_val)
        self._cache_point(key, result)
        return result
    
    def query_batch(self, coords: List[Tuple[float, float]]) -> List[float]:
        results = [self.default_val] * len(coords)

        to_compute_indices = []
        for idx, (lon, lat) in enumerate(coords):
            key = (round(lon, 6), round(lat, 6))
            cached_result = self._get_point_cache(key)
            if cached_result is not None:
                results[idx] = cached_result
            else:
                to_compute_indices.append(idx)
        
        if not to_compute_indices:
            return results

        tile_groups = {}
        for idx in to_compute_indices:
            lon, lat = coords[idx]
            tile_name = self._lonlat_to_tile_name(int(lon), int(lat))
            tile_groups.setdefault(tile_name, []).append(idx)

        for tile_name, indices in tile_groups.items():
            tile = self._get_tile(tile_name)
            
            for idx in indices:
                lon, lat = coords[idx]
                if tile is None:
                    result = self.default_val
                else:
                    result = tile.sample(lon, lat, self.default_val)
                results[idx] = result
                self._cache_point((round(lon, 6), round(lat, 6)), result)

        return results
    
    @property
    def avaliable_files(self) -> List[str]:
        """获取所有可用的 ASTER GDEM 瓦片文件名"""
        return [f for f in os.listdir(self.dem_dir) if f.endswith('.tif')]
    
    @property
    def avaliable_areas(self) -> List[LLBBox]:
        """获取所有可访问的区域范围"""
        areas = []
        for f in self.avaliable_files:
            try:
                lon, lat = self._tile_name_to_lonlat(f)
                areas.append(LLBBox(
                    lon_min=lon, lon_max=lon + 1.0,
                    lat_min=lat, lat_max=lat + 1.0
                ))
            except: 
                pass
        return areas

    def check_avaliable(self, area: LLBBox) -> bool:
        if area.lon_min == 118.0 and area.lat_min == 25.0:
            pass
        return any(
            avaliable_area.contains(area)
            for avaliable_area in self.avaliable_areas
        )

    @staticmethod
    def _tile_name_to_lonlat(tile_name: str) -> tuple[float, float]:
        """
        从 ASTER GDEM 瓦片文件名解析对应的经纬度（整数度数）
        """
        # 1: 纬度符号（N/S） 2: 纬度数字（2位） 3: 经度符号（E/W） 4: 经度数字（3位）
        pattern = r"^ASTGTMV003_(N|S)(\d{2})(E|W)(\d{3})_dem\.tif$"
        match = re.match(pattern, tile_name)
        if not match:
            raise ValueError(
                f"无效的 ASTER GDEM 瓦片文件名：{tile_name}\n"
                f"正确格式应为：ASTGTMV003_[N/S]xx[E/W]xxx_dem.tif\n"
                f"示例：ASTGTMV003_N30E120_dem.tif、ASTGTMV003_S05W075_dem.tif"
            )
        # 提取正则分组结果
        lat_sign, lat_num, lon_sign, lon_num = match.groups()
        lat = int(lat_num) if lat_sign == "N" else -int(lat_num)
        lon = int(lon_num) if lon_sign == "E" else -int(lon_num)
        # 返回浮点数类型（与原函数输入类型一致）
        return float(lon), float(lat)

    def close(self):
        self._point_cache.clear()
