import os
import threading
import logging
from typing import Dict, ClassVar, Optional, Tuple
from filelock import FileLock
import tempfile
import atexit
import numpy as np
import rasterio
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, PrivateAttr
from pyproj import Transformer
from affine import Affine

from .shared_memory import SharedMemory


class AsterGDEMTile(BaseModel):
    name: str
    path: str
    transformer: Transformer 
    affine: Affine
    
    shape: Tuple[int, ...]
    dtype: np.dtype

    _array_cache: Optional[NDArray] = PrivateAttr(default=None)
    _shm_handle: Optional[SharedMemory] = PrivateAttr(default=None)

    _instances: ClassVar[Dict[str, "AsterGDEMTile"]] = {}
    _lock: ClassVar[threading.Lock] = threading.Lock()
    _is_owner: bool = PrivateAttr(default=False)
    
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

    @property
    def array(self) -> NDArray:
        if self._array_cache is not None:
            return self._array_cache

        # 子进程（或当前进程）通过名字连接到现有的共享内存
        try:
            shm = SharedMemory(name=self.name, track=False)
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
                    shape = ds.shape
                    dtype = np.dtype(ds.dtypes[0])
                    affine = ds.transform
                    crs = ds.crs

                transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

                shm, shared_arr, is_owner = cls._open_shared_array(name, shape, dtype)
                if is_owner:
                    try:
                        with rasterio.open(path) as ds:
                            shared_arr[:] = ds.read(1)[:]
                    except Exception:
                        shm.close()
                        shm.unlink()
                        raise
            
            instance = cls(
                name=name,
                path=path,
                transformer=transformer,
                affine=affine,
                shape=shape,
                dtype=dtype
            )
            
            instance._shm_handle = shm 
            instance._array_cache = shared_arr
            instance._is_owner = is_owner
            if instance._is_owner:
                atexit.register(instance.unlink)
            else:
                atexit.register(instance.close)
            
            cls._instances[name] = instance
            return instance

    @staticmethod
    def _open_shared_array(
        name: str,
        shape: Tuple[int, ...],
        dtype: np.dtype
    ) -> Tuple[SharedMemory, NDArray, bool]:
        try:
            shm = SharedMemory(name=name, track=False)
            shared_arr = np.ndarray(shape, dtype=dtype, buffer=shm.buf)
            logging.info("已连接共享内存 %s", shm.name)
            return shm, shared_arr, False
        except FileNotFoundError:
            size = int(np.prod(shape)) * dtype.itemsize
            shm = SharedMemory(create=True, size=size, name=name, track=False)
            shared_arr = np.ndarray(shape, dtype=dtype, buffer=shm.buf)
            logging.info("已创建共享内存 %s", shm.name)
            return shm, shared_arr, True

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

    def close(self):
        if self._shm_handle:
            self._array_cache = None
            self._shm_handle.close()
            self._shm_handle = None

    def unlink(self):
        """
        【重要】物理删除共享内存。
        应该只由创建共享内存的进程调用一次。
        """
        if self._shm_handle:
            try:
                shm = self._shm_handle
                self._array_cache = None
                self._shm_handle = None
                shm.close()
                if self._is_owner:
                    shm.unlink()
                    logging.info("已释放共享内存 %s", shm.name)
            except FileNotFoundError:
                pass

    @classmethod
    def unlink_owned(cls) -> None:
        for instance in list(cls._instances.values()):
            if instance._is_owner:
                instance.unlink()
