from typing import Any, List, Tuple, Union, Protocol, Type, runtime_checkable
    

@runtime_checkable
class HLADataType(Protocol):
    @classmethod
    def encode(self, value: Any) -> bytes: ...
    @classmethod
    def decode(self, b: bytes) -> Any: ...