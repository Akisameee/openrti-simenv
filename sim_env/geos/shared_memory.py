from multiprocessing import resource_tracker, shared_memory
from multiprocessing.shared_memory import _posixshmem


class SharedMemory:
    def __init__(
        self,
        name: str | None = None,
        create: bool = False,
        size: int = 0,
        track: bool = True,
    ) -> None:
        self._track = track
        self._shm = shared_memory.SharedMemory(name=name, create=create, size=size)
        if not self._track:
            self._unregister_from_resource_tracker()

    @property
    def name(self) -> str:
        return self._shm.name

    @property
    def size(self) -> int:
        return self._shm.size

    @property
    def buf(self) -> memoryview:
        return self._shm.buf

    def close(self) -> None:
        self._shm.close()

    def unlink(self) -> None:
        if self._track:
            self._shm.unlink()
        else:
            _posixshmem.shm_unlink(self._shm._name)

    def _unregister_from_resource_tracker(self) -> None:
        # Python 3.12 没有 SharedMemory(track=False)，这里模拟 Python 3.13 的语义。
        try:
            resource_tracker.unregister(self._shm._name, "shared_memory")
        except Exception:
            pass
