from __future__ import annotations

from typing import Annotated, ClassVar, Dict, List

from pydantic import Field

from hla import (
    HLAFixedRecord,
    HLAIntEnumDataType,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAVariantAlternativeAnnotation,
    HLAVariantRecord,
    HLAVariantRecordAnnotation,
    HLAfloat64BE,
    HLAinteger32BE,
    HLAvariableArray,
)
from hla.types.base import HLAfloat32BE, HLAoctet
from sim_env.utils import NamedEnumMixin


class AntennaPatternTypeEnum32(NamedEnumMixin, HLAIntEnumDataType):
    OmniDirectional = 0
    Beam = 1
    SphericalHarmonic = 2


class ReferenceSystemEnum8(NamedEnumMixin, HLAIntEnumDataType):
    WorldCoordinates = 1
    EntityCoordinates = 2


class OmniAntennaStruct(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    gain: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="全向增益 (dBi)"
    )]


class BeamAntennaStruct(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    max_gain: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="最大增益 (dBi)"
    )]
    min_gain: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="最小增益 (dBi)"
    )]
    beam_azimuth_beamwidth: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat32BE,
        semantics="方位角波束宽度 (rad)"
    )]
    beam_elevation_beamwidth: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat32BE,
        semantics="俯仰角波束宽度 (rad)"
    )]
    reference_system: Annotated[ReferenceSystemEnum8, HLARecordFieldAnnotation(
        ReferenceSystemEnum8,
        semantics="参考坐标系"
    )]
    azimuth_decay: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="方位角旁瓣衰减因子"
    )]
    elevation_decay: Annotated[float, HLARecordFieldAnnotation(
        HLAfloat64BE,
        semantics="俯仰角旁瓣衰减因子"
    )]


CoefficientsLengthlessArray1Plus = HLAvariableArray[HLAfloat32BE]


class OctetArray3(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    octet0: Annotated[int, HLARecordFieldAnnotation(HLAoctet)]
    octet1: Annotated[int, HLARecordFieldAnnotation(HLAoctet)]
    octet2: Annotated[int, HLARecordFieldAnnotation(HLAoctet)]

    @classmethod
    def zero(cls) -> "OctetArray3":
        return cls.model_construct_fast(octet0=0, octet1=0, octet2=0)


class SphericalHarmonicAntennaStruct(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    order: Annotated[int, HLARecordFieldAnnotation(
        HLAinteger32BE,
        semantics="球谐展开最高阶"
    )]
    coefficients: Annotated[List[float], HLARecordFieldAnnotation(
        CoefficientsLengthlessArray1Plus,
        semantics="球谐展开系数"
    )]
    reference_system: Annotated[ReferenceSystemEnum8, HLARecordFieldAnnotation(
        ReferenceSystemEnum8,
        semantics="参考坐标系"
    )]
    padding: Annotated[OctetArray3, HLARecordFieldAnnotation(
        OctetArray3,
        semantics="32 bit 对齐填充"
    )] = Field(default_factory=OctetArray3.zero)


class AntennaPatternVariantStruct(
    HLAVariantRecord,
    meta_field=HLAVariantRecordAnnotation(
        discriminant="AntennaPatternType",
        data_type=AntennaPatternTypeEnum32,
        semantics="天线辐射方向图、空间方向和极化信息"
    ),
):
    __hla_alternatives__: ClassVar[Dict[
        AntennaPatternTypeEnum32,
        HLAVariantAlternativeAnnotation
    ]] = {
        AntennaPatternTypeEnum32.OmniDirectional: HLAVariantAlternativeAnnotation(
            name="OmniDirectionalAntenna",
            data_type=OmniAntennaStruct,
            enumerator="OmniDirectional",
            semantics="全向天线方向图"
        ),
        AntennaPatternTypeEnum32.Beam: HLAVariantAlternativeAnnotation(
            name="BeamAntenna",
            data_type=BeamAntennaStruct,
            enumerator="Beam",
            semantics="以波束坐标系表示的天线方向图"
        ),
        AntennaPatternTypeEnum32.SphericalHarmonic: HLAVariantAlternativeAnnotation(
            name="SphericalHarmonicAntenna",
            data_type=SphericalHarmonicAntennaStruct,
            enumerator="SphericalHarmonic",
            semantics="以球谐展开表示的天线方向图"
        ),
    }

    @classmethod
    def omni(cls, omni_antenna: OmniAntennaStruct) -> "AntennaPatternVariantStruct":
        return cls.model_construct_fast(
            discriminant=AntennaPatternTypeEnum32.OmniDirectional,
            value=omni_antenna,
        )

    @classmethod
    def beam(cls, beam_antenna: BeamAntennaStruct) -> "AntennaPatternVariantStruct":
        return cls.model_construct_fast(
            discriminant=AntennaPatternTypeEnum32.Beam,
            value=beam_antenna,
        )
