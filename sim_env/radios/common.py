from enum import IntEnum
from functools import cached_property
from typing import Annotated

from hla import (
    HLAFixedRecord,
    HLAIntEnumDataType,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAinteger32BE,
)

from sim_env.utils import NamedEnumMixin


class FrequencyBand(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    freq_min: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]
    freq_max: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]

    @classmethod
    def empty(cls) -> "FrequencyBand":
        return cls.model_construct_fast(freq_min=0, freq_max=0)

    @classmethod
    def from_midpoint(cls, midpoint: float, bandwidth: float) -> "FrequencyBand":
        if bandwidth <= 0: return cls.empty()
        return cls.model_construct_fast(
            freq_min=int(midpoint - bandwidth / 2),
            freq_max=int(midpoint + bandwidth / 2),
        )

    def __tuple__(self) -> tuple[int, int]:
        return (self.freq_min, self.freq_max)

    def __str__(self) -> str:
        return str(self.__tuple__())
    
    @property
    def bandwidth(self) -> float:
        return float(max(0, self.freq_max - self.freq_min))

    @property
    def midpoint(self) -> float:
        return (self.freq_min + self.freq_max) / 2.0

    def check_overlap(self, other: "FrequencyBand") -> bool:
        return self.freq_min < other.freq_max and self.freq_max > other.freq_min

    def contains(self, other: "FrequencyBand") -> bool:
        return self.freq_min <= other.freq_min and self.freq_max >= other.freq_max

    def overlap(self, other: "FrequencyBand") -> float:
        return float(max(0, min(self.freq_max, other.freq_max) - max(self.freq_min, other.freq_min)))

    def overlap_ratio(self, other: "FrequencyBand") -> float:
        bandwidth = self.bandwidth
        if bandwidth <= 0:
            return 0.0
        return self.overlap(other) / bandwidth
    
    def __hash__(self):
        return hash((self.freq_min, self.freq_max))


class FreqHopTableType(NamedEnumMixin, IntEnum):
    Lorenz = 0
    Mseq = 1


class ModulationType(NamedEnumMixin, HLAIntEnumDataType):
    BPSK = 2
    QPSK = 4
    PSK8 = 8
    QAM16 = 16
    QAM64 = 64
    QAM256 = 256
    QAM1024 = 1024
    QAM4096 = 4096

    @cached_property
    def spectral_efficiency(self) -> float:
        return float(self.value.bit_length() - 1)
