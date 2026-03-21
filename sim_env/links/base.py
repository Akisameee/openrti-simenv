from pydantic import Field
from typing import Annotated, Optional, List

from ..base import Team, ProtocolType
from ..utils import NamedEnumMixin
from hla import (
    HLAObject,
    HLAObjectClassMetaField,
    HLAAttributeMetaField,
    HLAinteger32BE,
    HLAfloat64BE,
    HLAboolean,
    HLAunicodeString,
    HLAIntEnumDataType,
    HLAvariableArray
)


class LinkData(HLAObject, meta_field=HLAObjectClassMetaField()):
    lid: Annotated[int, HLAAttributeMetaField(
        HLAinteger32BE,
        order="Receive",
        semantics="链路ID"
    )]
    name: Annotated[Optional[str], HLAAttributeMetaField(
        HLAunicodeString,
        order="Receive",
        semantics="链路名称"
    )] = Field(None)
    from_uid: Annotated[int, HLAAttributeMetaField(
        HLAinteger32BE,
        order="Receive",
        semantics="起始节点ID"
    )]
    to_uid: Annotated[int, HLAAttributeMetaField(
        HLAinteger32BE,
        order="Receive",
        semantics="目标节点ID"
    )]
    protocol_type: Annotated[ProtocolType, HLAAttributeMetaField(
        HLAinteger32BE,
        order="Receive",
        semantics="链路协议类型"
    )]
    distance: Annotated[Optional[float], HLAAttributeMetaField(
        HLAfloat64BE,
        order="Receive",
        semantics="距离"
    )] = Field(None)
    available: Annotated[bool, HLAAttributeMetaField(
        HLAboolean,
        order="Receive",
        semantics="是否可用"
    )] = False
    freq: Annotated[float, HLAAttributeMetaField(
        HLAfloat64BE,
        order="Receive",
        semantics="工作频率"
    )]
    path_loss: Annotated[Optional[float], HLAAttributeMetaField(
        HLAfloat64BE,
        order="Receive",
        semantics="路损"
    )] = Field(None)
    sinr: Annotated[Optional[float], HLAAttributeMetaField(
        HLAfloat64BE,
        order="Receive",
        semantics="信噪比"
    )] = Field(None)

    