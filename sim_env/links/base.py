from pydantic import Field
from typing import Annotated, Optional, List, Tuple

from ..base import Team, ProtocolType
from ..utils import NamedEnumMixin
from hla import (
    HLAObject,
    HLAObjectClassAnnotation,
    HLAAttributeAnnotation,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAboolean,
    HLAunicodeString,
    HLAIntEnumDataType,
    HLAvariableArray
)

class LinkType(NamedEnumMixin, HLAIntEnumDataType):
    """链路类型枚举"""
    NETWORKING = 0
    TRANSMIT = 1

class LinkData(HLAObject, meta_field=HLAObjectClassAnnotation()):
    name: Annotated[Optional[str], HLAAttributeAnnotation(
        HLAunicodeString, order="Receive", semantics="链路名称"
    )] = Field(None)
    from_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="起始节点ID"
    )]
    to_uid: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="目标节点ID"
    )]
    type: Annotated[LinkType, HLAAttributeAnnotation(
        LinkType, order="Receive", semantics="链路类型"
    )]
    protocol_type: Annotated[ProtocolType, HLAAttributeAnnotation(
        ProtocolType, order="Receive", semantics="链路协议类型"
    )]
    distance: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="距离"
    )] = Field(None)
    active: Annotated[bool, HLAAttributeAnnotation(
        HLAboolean, order="Receive", semantics="是否被当前拓扑激活"
    )] = False
    freq: Annotated[int, HLAAttributeAnnotation(
        HLAinteger32BE, order="Receive", semantics="工作频率"
    )]
    path_loss: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="路损"
    )] = Field(None)
    sinr: Annotated[Optional[float], HLAAttributeAnnotation(
        HLAfloat64BE, order="Receive", semantics="信噪比"
    )] = Field(None)

    @property
    def edge(self) -> Tuple[int, int]:
        return (self.from_uid, self.to_uid)

    
