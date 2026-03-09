import construct as cs
from typing import Any, List, Tuple, Union, Protocol, Type, runtime_checkable
    

@runtime_checkable
class HLADataType(Protocol):
    _construct: cs.Construct
    @classmethod
    def encode(cls, value: Any) -> bytes: ...
    @classmethod
    def decode(cls, b: bytes) -> Any: ...


class HLAPrimitiveDataType:
    _construct: cs.Construct

    @classmethod
    def encode(cls, value: Any) -> bytes:
        return cls._construct.build(value)
    
    @classmethod
    def decode(cls, b: bytes) -> Any:
        return cls._construct.parse(b)
    

class HLAASCIIchar(HLAPrimitiveDataType): _construct = cs.Bytes(1)
class HLAunicodeChar(HLAPrimitiveDataType): _construct = cs.Int16ub
class HLAboolean(HLAPrimitiveDataType): _construct = cs.Flag
class HLAbyte(HLAPrimitiveDataType): _construct = cs.Prefixed(cs.Int32ub, cs.GreedyBytes)
class HLAoctet(HLAPrimitiveDataType): _construct = cs.Int8ub

class HLAinteger16BE(HLAPrimitiveDataType): _construct = cs.Int16sb
class HLAinteger32BE(HLAPrimitiveDataType): _construct = cs.Int32sb
class HLAinteger64BE(HLAPrimitiveDataType): _construct = cs.Int64sb

class HLAfloat32BE(HLAPrimitiveDataType): _construct = cs.Float32b
class HLAfloat64BE(HLAPrimitiveDataType): _construct = cs.Float64b

class HLAASCIIstring(HLAPrimitiveDataType): _construct = cs.PascalString(cs.Int32sb, "ascii")
class HLAunicodeString(HLAPrimitiveDataType): _construct = cs.PascalString(cs.Int32sb, "utf-16-be")
