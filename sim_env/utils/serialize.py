from enum import Enum
from functools import lru_cache
from typing import Type, Any
from pydantic_core import core_schema

class NamedEnumMixin:
    """
    一个特殊的枚举基类。
    继承自它的枚举在 Pydantic 中会自动通过 .name 进行校验和 JSON 序列化。
    """

    @classmethod
    def __get_pydantic_core_schema__(
        cls: Type[Enum],
        source_type: Type[Any],
        handler: Any
    ) -> core_schema.CoreSchema:
        # 确保该 Mixin 只用于 Enum 子类
        if not issubclass(cls, Enum):
            return handler(source_type)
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
    
from typing import List, Any, Annotated, get_args, get_origin
from pydantic import BaseModel, GetCoreSchemaHandler
from pydantic_core import core_schema

class PydanticListMixin:
    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        """
        动态识别子类继承的 list[T] 中的 T，并构建校验逻辑
        """
        # 1. 自动提取 T 的类型
        # 我们从 cls.__orig_bases__ 中寻找继承自 list 的基类
        item_type: Any = Any
        for base in getattr(cls, "__orig_bases__", []):
            # 检查是否是 list[T] 这种形式
            if get_origin(base) is list:
                args = get_args(base)
                if args:
                    item_type = args[0]
                    break
        
        # 2. 返回核心 Schema
        return core_schema.no_info_after_validator_function(
            cls,  # 校验通过后，调用子类的 __init__
            handler(list[item_type]),  # 动态生成 list[T] 的校验器
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda instance: list(instance), # 序列化时强转回 list
                when_used='json-unless-none'
            ),
        )