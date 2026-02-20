from typing import Type, TypeVar, Any, Dict
from pydantic import BaseModel, ConfigDict

T = TypeVar("T", bound="BaseModel")

def ultralight_setattr(cls: Type[T]) -> Type[T]:
    # 获取模型定义的字段名
    field_names = set(cls.model_fields.keys())
    
    # 2. 提取私有字段名 (PrivateAttr)
    # Pydantic V2 将私有字段存储在 model_private_fields 字典中
    private_names = set(cls.__private_attributes__.keys())

    def __fast_setattr__(self: BaseModel, name: str, value: Any) -> None:
        if name in field_names:
            # 直接改字典，这是最快的
            self.__dict__[name] = value
            self.__pydantic_fields_set__.add(name)
        elif name in private_names:
            # 这里的字典可能为 None，需要处理
            if self.__pydantic_private__ is None:
                object.__setattr__(self, '__pydantic_private__', {})
            self.__pydantic_private__[name] = value
        else:
            # 兜底：处理非字段属性（比如你自己临时加的属性）
            object.__setattr__(self, name, value)

    cls.__setattr__ = __fast_setattr__
    return cls


class FastBaseModel(BaseModel):
    model_config = ConfigDict(validate_assignment=False)

    @classmethod
    def model_construct_fast(cls: Type[T], data: Dict[str, Any], private_data: Dict[str, Any] = None) -> T:
        obj = cls.__new__(cls)
        obj.__dict__.update(data)
        
        if private_data:
            object.__setattr__(obj, '__pydantic_private__', private_data)
        else:
            object.__setattr__(obj, '__pydantic_private__', None)
            
        object.__setattr__(obj, '__pydantic_fields_set__', set(data.keys()))
        object.__setattr__(obj, '__pydantic_extra__', None)
        
        return obj
    
    def set_attr_fast(self, key: str, value: Any) -> None:
        self.__dict__[key] = value

    def set_private_attr_fast(self, key: str, value: Any) -> None:
        self.__pydantic_private__[key] = value