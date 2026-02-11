from enum import Enum
from functools import lru_cache
from typing import Type, Any
from pydantic_core import core_schema

class NamedEnum(Enum):
    """
    一个特殊的枚举基类。
    继承自它的枚举在 Pydantic 中会自动通过 .name 进行校验和 JSON 序列化。
    """

    @classmethod
    def __get_pydantic_core_schema__(
        cls: Type["NamedEnum"],
        source_type: Type[Any],
        handler: Any
    ) -> core_schema.CoreSchema:
# 1. 获取 Pydantic 对该枚举生成的标准 Schema
        # 这一步非常重要，它能消除 "ArbitraryTypeWarning"，因为它使用了 Pydantic 内置的解析逻辑
        standard_schema = handler(source_type)

        # 2. 定义反序列化逻辑：在标准校验之前，尝试把字符串 Name 转为枚举成员
        def validate_from_name(value: Any) -> Any:
            if isinstance(value, str):
                try:
                    return cls[value]
                except KeyError:
                    # 如果匹配不上，返回原值，让 standard_schema 去抛出标准的枚举错误信息
                    return value
            return value

        # 3. 定义序列化逻辑：增加类型检查，防止处理非枚举对象
        def serialize_to_name(instance: Any) -> Any:
            if isinstance(instance, Enum):
                return instance.name
            return instance # 如果已经是 dict 或 str，直接返回，避免报错

        # 4. 组装 Schema
        return core_schema.no_info_before_validator_function(
            validate_from_name,
            standard_schema,
            serialization=core_schema.plain_serializer_function_ser_schema(
                serialize_to_name,
                when_used='always'
            ),
        )

import json
from dataclasses import dataclass, replace, asdict, is_dataclass
from typing import Any, Type, TypeVar, Dict, Optional, Union, ClassVar
from pydantic import TypeAdapter, GetCoreSchemaHandler, ConfigDict
from pydantic_core import CoreSchema

T = TypeVar("T")

class BaseModelMixin:
    """
    一个用于 Dataclass 的 Mixin，提供类似 Pydantic BaseModel 的 API。
    建议配合 @dataclass(slots=True) 使用以获得最大性能。
    """
    
    __pydantic_complete__: ClassVar[bool] = True
    __pydantic_core_schema__: ClassVar[Optional[CoreSchema]] = None
    _type_adapter: ClassVar[Optional[TypeAdapter]] = None

    @classmethod
    def _get_adapter(cls) -> TypeAdapter:
        if cls._type_adapter is None:
            config = getattr(cls, "model_config", None)
            cls._type_adapter = TypeAdapter(cls, config=config)
        return cls._type_adapter

    @classmethod
    def model_validate(cls: Type[T], obj: Any) -> T:
        return cls._get_adapter().validate_python(obj)

    @classmethod
    def model_validate_json(cls: Type[T], json_data: Union[str, bytes]) -> T:
        return cls._get_adapter().validate_json(json_data)

    @classmethod
    def construct(cls: Type[T], **values: Any) -> T:
        return cls(**values)

    def model_dump(self, **kwargs) -> Dict[str, Any]:
        return self._get_adapter().dump_python(self, **kwargs)

    def model_dump_json(self, **kwargs) -> str:
        return self._get_adapter().dump_json(self, **kwargs).decode("utf-8")

    def model_copy(self: T, update: Optional[Dict[str, Any]] = None, deep: bool = False) -> T:
        if deep:
            import copy
            new_obj = copy.deepcopy(self)
            if update:
                return replace(new_obj, **update)
            return new_obj
        
        if update:
            return replace(self, **update)
        else:
            return replace(self)

    # --- 兼容性别名 (如果你需要兼容旧代码) ---
    def dict(self, **kwargs):
        return self.model_dump(**kwargs)
    
    def json(self, **kwargs):
        return self.model_dump_json(**kwargs)
    
    @classmethod
    def parse_obj(cls, obj):
        return cls.model_validate(obj)