import os
import threading
from typing import Dict, ClassVar, Optional, Tuple
from multiprocessing import shared_memory
from filelock import FileLock
import tempfile
import atexit
import numpy as np
import rasterio
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, PrivateAttr
from pyproj import Transformer
from affine import Affine


class AsterGDEMTile(BaseModel):
    name: str
    path: str
    transformer: Transformer 
    affine: Affine
    
    shape: Tuple[int, ...]
    dtype: np.dtype

    _array_cache: Optional[NDArray] = PrivateAttr(default=None)
    _shm_handle: Optional[shared_memory.SharedMemory] = PrivateAttr(default=None)

    _instances: ClassVar[Dict[str, "AsterGDEMTile"]] = {}
    _lock: ClassVar[threading.Lock] = threading.Lock()
    _owner_pid: int = PrivateAttr(default_factory=os.getpid)
    
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

    @property
    def array(self) -> NDArray:
        if self._array_cache is not None:
            return self._array_cache

        # 子进程（或当前进程）通过名字连接到现有的共享内存
        try:
            shm = shared_memory.SharedMemory(name=self.name)
            self._shm_handle = shm
        except FileNotFoundError:
            raise RuntimeError(f"共享内存 {self.name} 丢失，可能是主进程已释放。")

        # 创建 NumPy 视图（Zero-copy，零内存开销）
        arr = np.ndarray(
            self.shape, 
            dtype=self.dtype, 
            buffer=shm.buf
        )
        self._array_cache = arr
        return arr

    @classmethod
    def from_path(cls, path: str) -> Optional["AsterGDEMTile"]:
        name = os.path.basename(path)
        if name in cls._instances:
            return cls._instances[name]

        if not os.path.exists(path):
            return None
        
        with cls._lock:
            if name in cls._instances:
                return cls._instances[name]
            
            lock_path = os.path.join(tempfile.gettempdir(), f"{name}.lock")
            with FileLock(lock_path):
                with rasterio.open(path) as ds:
                    raw_data: NDArray = ds.read(1)
                    affine = ds.transform
                    crs = ds.crs

                transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

                try:
                    shm = shared_memory.SharedMemory(name=name)
                    shared_arr = np.ndarray(raw_data.shape, dtype=raw_data.dtype, buffer=shm.buf)
                    print(f"已连接共享内存 {shm.name}")
                except FileNotFoundError:
                    shm = shared_memory.SharedMemory(create=True, size=raw_data.nbytes, name=name)
                    shared_arr = np.ndarray(raw_data.shape, dtype=raw_data.dtype, buffer=shm.buf)
                    shared_arr[:] = raw_data[:]
                    print(f"已创建共享内存 {shm.name}")
            
            instance = cls(
                name=name,
                path=path,
                transformer=transformer,
                affine=affine,
                shape=raw_data.shape,
                dtype=raw_data.dtype
            )
            
            instance._shm_handle = shm 
            instance._array_cache = shared_arr
            if os.getpid() == instance._owner_pid:
                atexit.register(instance.unlink)
            
            cls._instances[name] = instance
            return instance

    def sample(self, lon: float, lat: float, default_val: float = 0.0) -> float:
        try:
            x, y = self.transformer.transform(lon, lat)
            col, row = ~self.affine * (x, y)
            row, col = int(row), int(col)
            
            # 调用 self.array 属性，触发共享内存连接
            h, w = self.array.shape 
            if 0 <= row < h and 0 <= col < w:
                return float(self.array[row, col])
            return default_val
        except Exception:
            return default_val

    def unlink(self):
        """
        【重要】物理删除共享内存。
        应该只由主进程在程序退出前调用一次。
        """
        if self._shm_handle:
            try:
                self._shm_handle.close()
                if os.getpid() == self._owner_pid:
                    self._shm_handle.unlink()
                    print(f"已释放共享内存 {self._shm_handle.name}")
            except FileNotFoundError:
                pass