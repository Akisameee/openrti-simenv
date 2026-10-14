import numpy as np
import random
from typing import List, Optional, Dict, ClassVar, Any
from numpy.typing import NDArray
from pydantic import BaseModel, Field, field_serializer
from pathlib import Path
from abc import ABC, abstractmethod
from collections import Counter

from sim_env.common import ProtocolType
from .common import FrequencyBand
from .core import generate_indices_kernel, generate_m_sequence

CACHE_DIR = Path("./sim_env/radios/.cache/")

class FrequencyRange(BaseModel):
    name: str
    freq_min: float
    freq_max: float
    protocol_type: ProtocolType = Field(default=ProtocolType.Base)
    split_interval: float = Field(default=1e6)
    n_split: int = Field(default=None)

    def __hash__(self):
        return hash((
            self.name, self.freq_min, self.freq_max,
            self.protocol_type, self.split_interval
        ))
    
    def __str__(self) -> str:
        return str(self.__tuple__())
    
    def __tuple__(self) -> tuple[float, float]:
        return (self.freq_min, self.freq_max)
    
    def rand_freq(self) -> float:
        return random.uniform(self.freq_min, self.freq_max)
    
    def in_range(self, freq: float) -> bool:
        return freq >= self.freq_min and freq <= self.freq_max
    
    @property
    def midpoint(self) -> float:
        return (self.freq_min + self.freq_max) / 2.0
    
    def band_split(self, interval: float = None) -> List[FrequencyBand]:
        interval = self.split_interval if interval is None else interval
        freq_mins = np.arange(self.freq_min, self.freq_max, interval)
        if self.n_split is not None and self.n_split < len(freq_mins):
            freq_mins = freq_mins[:self.n_split]
        return [
            FrequencyBand.model_construct_fast(
                freq_min=int(freq_min),
                freq_max=int(min(freq_min + interval, self.freq_max)),
            )
            for freq_min in freq_mins
            if int(min(freq_min + interval, self.freq_max)) > int(freq_min)
        ]

class FrequencySource(ABC):

    @abstractmethod
    def get_band(self, ptr: int) -> FrequencyBand:
        pass

class FrequencyHopTable(FrequencySource):
    """跳频表：基于 Lorenz 混沌系统生成跳频序列"""
    _indices_mem_cache: ClassVar[Dict[FrequencyRange, NDArray]] = {}

    def __init__(self, freq_range: FrequencyRange) -> None:
        self.freq_range = freq_range
        # 1. 构建频段池
        self.freq_bands = self.freq_range.band_split()
        self.band_interval = self.freq_range.split_interval
        self.seq_len = int(1e4)
        if len(self.freq_bands) == 0:
            raise ValueError(f"No frequencies generated. Check range and interval ({freq_range.split_interval}).")
        # 2. 生成索引序列
        self._indices = self._generate_sequence()
        counter = Counter(self._indices)
        values = np.arange(64)
        counts = np.array([counter.get(v, 0) for v in values])
        # 3. 初始化指针
        self._ptr = random.randint(0, self.seq_len - 1)

    def _get_cache_key(self) -> str:
        return f"{self.__class__.__name__}_{self.freq_range.name}_{self.band_interval}_{len(self.freq_bands)}_{self.seq_len}.npz"

    @abstractmethod
    def _generate_sequence(self) -> NDArray:
        pass
    
    def get_band(self, ptr: int) -> FrequencyBand:
        """获取频段"""
        idx = self._indices[ptr % self.seq_len]
        return self.freq_bands[idx]

    def hop(self):
        """跳频：移动指针到下一步"""
        self._ptr += 1
        if self._ptr >= self.seq_len:
            self._ptr = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "band_interval": self.band_interval,
            "n_split": len(self.freq_bands),
            "seq_len": self.seq_len,
            "indices": self._indices.tolist(),
            "ptr": self._ptr
        }
    
class LorenzFreqHopTable(FrequencyHopTable):

    def _generate_sequence(self) -> NDArray:
        """调用 Numba 函数预生成或从缓存加载索引表"""
        cache_key = self.freq_range  # 用于内存缓存的键 (必须是可哈希的)
        cache_filename = self._get_cache_key()
        cache_path = CACHE_DIR / cache_filename

        # --- 1. 检查内存缓存 ---
        if cache_key in self._indices_mem_cache:
            # print(f"Loaded indices from memory cache for {cache_filename}")
            return self._indices_mem_cache[cache_key]

        # --- 2. 检查文件缓存 ---
        if cache_path.exists():
            try:
                # np.load 返回一个 NpzFile 对象，需要通过键 'indices' 访问数组
                data = np.load(cache_path)
                indices = data['indices']
                print(f"Loaded indices from file cache: {cache_path}")
                
                # 存入内存缓存，以备下次使用
                self._indices_mem_cache[cache_key] = indices
                return indices
            except Exception as e:
                # 文件损坏或加载失败，记录错误并继续生成
                print(f"Error loading cache file {cache_path}: {e}. Regenerating.")
        
        # --- 3. 缓存不存在，生成序列 ---
        
        # 确保缓存目录存在
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        
        print(f"Generating new chaos sequence for {cache_filename}...")
        # x0 = random.uniform(-15, 15)
        # y0 = random.uniform(-5, 5)
        # z0 = random.uniform(-10, 10)
        x0, y0, z0 = 3, 1, 4
        
        # 调用外部函数 (假设 generate_indices_kernel 已定义)
        indices = generate_indices_kernel(
            length=self.seq_len,
            pool_size=len(self.freq_bands),
            x0=x0, y0=y0, z0=z0
        )
        
        # --- 4. 保存到文件缓存和内存缓存 ---
        try:
            # 使用 np.savez 保存数组
            np.savez(cache_path, indices=indices)
            # print(f"Saved new indices to file cache: {cache_path}")
        except Exception as e:
            print(f"Error saving cache file {cache_path}: {e}")

        self._indices_mem_cache[cache_key] = indices
        return indices

class MSeqFreqHopTable(FrequencyHopTable):
    """跳频表：基于 m序列 (LFSR) 生成跳频序列"""
    def _generate_sequence(self) -> np.ndarray:
        """调用 Numba 生成 m序列索引或从缓存加载"""
        cache_key = (self.freq_range, "mseq")  # 增加标识区分混沌序列
        cache_filename = f"mseq_{self._get_cache_key()}"
        cache_path = CACHE_DIR / cache_filename

        # 1. 检查内存缓存
        if cache_key in self._indices_mem_cache:
            return self._indices_mem_cache[cache_key]

        # 2. 检查文件缓存
        if cache_path.exists():
            try:
                data = np.load(cache_path)
                indices = data['indices']
                self._indices_mem_cache[cache_key] = indices
                return indices
            except Exception as e:
                print(f"Error loading m-seq cache: {e}. Regenerating.")

        # 3. 生成新序列
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Generating new m-sequence for {cache_filename}...")
        
        indices = generate_m_sequence(
            length=self.seq_len,
            pool_size=len(self.freq_bands),
            seed=0xACE1
        )

        # 4. 保存缓存
        try:
            np.savez(cache_path, indices=indices)
        except Exception as e:
            print(f"Error saving m-seq cache: {e}")

        self._indices_mem_cache[cache_key] = indices
        return indices
    
class FixedFrequencyBandSource(FrequencySource):
    def __init__(self, freq_band: FrequencyBand):
        self._freq_band = freq_band
    
    def get_band(self, ptr: int) -> FrequencyBand:
        return self._freq_band
