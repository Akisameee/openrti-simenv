from pydantic import BaseModel, ConfigDict
from pydantic._internal._model_construction import ModelMetaclass
from dataclasses import dataclass
import xml.etree.ElementTree as ET
from typing import (
    Type, Optional, TypeVar, ClassVar, Any, Dict, Tuple,
    get_type_hints, get_args, get_origin, Annotated,
    Protocol, runtime_checkable
)

T = TypeVar("T", bound="FastBaseModel")

class FastBaseModel(BaseModel):
    model_config = ConfigDict(validate_assignment=False)

    # @classmethod
    # def model_construct_fast(cls: Type[T], data: Dict[str, Any], private_data: Dict[str, Any] = None) -> T:
    #     obj = cls.__new__(cls)
    #     obj.__dict__.update(data)
        
    #     if private_data:
    #         object.__setattr__(obj, '__pydantic_private__', private_data)
    #     else:
    #         object.__setattr__(obj, '__pydantic_private__', None)
            
    #     object.__setattr__(obj, '__pydantic_fields_set__', set(data.keys()))
    #     object.__setattr__(obj, '__pydantic_extra__', None)
        
    #     return obj

    @classmethod
    def model_construct_fast(cls: Type[T], **data: Dict[str, Any]) -> T:
        obj = cls.__new__(cls)
        obj.__dict__.update(data)
        object.__setattr__(obj, '__pydantic_fields_set__', set(data.keys()))
        object.__setattr__(obj, '__pydantic_extra__', None)
        return obj
    
    def set_attr_fast(self, key: str, value: Any) -> None:
        self.__dict__[key] = value

    def set_private_attr_fast(self, key: str, value: Any) -> None:
        self.__pydantic_private__[key] = value

    def patch(self, model: Type[T]) -> None:
        for name in self.__dict__:
            self.set_attr_fast(name, getattr(model, name))
        for name in self.__pydantic_private__:
            self.set_private_attr_fast(name, getattr(model, name))

@dataclass
class HLAMetaField: pass


class HLAMetaclass(ModelMetaclass):
    def __new__(
        mcs,
        name: str,
        bases: Tuple[type[Any], ...],
        namespace: Dict[str, Any],
        meta_field: Optional[HLAMetaField] = None,
        **kwargs: Any
    ) -> "HLABaseModel":
        cls: "HLABaseModel" = super().__new__(mcs, name, bases, namespace, **kwargs)
        cls.__hla_meta__ = meta_field
        return cls


class HLABaseModel(FastBaseModel, metaclass=HLAMetaclass):
    __hla_meta__: ClassVar[Optional[HLAMetaField]]
    __hla_attr_metas__: ClassVar[Dict[str, HLAMetaField]]

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs):
        cls.__hla_attr_metas__ = {}
        super().__pydantic_init_subclass__(**kwargs)
        hints = get_type_hints(cls, include_extras=True)
        for field_name, hint in hints.items():
            if get_origin(hint) is not Annotated:
                continue
            metadata = [m for m in get_args(hint)[1:] if isinstance(m, HLAMetaField)]
            if not metadata:
                continue
            meta: HLAMetaField = metadata[0]
            cls.__hla_attr_metas__[field_name] = meta

    def model_dump_hla(self) -> Dict[str, Any]:
        return {name: self.__dict__[name] for name in self.__hla_attr_metas__}