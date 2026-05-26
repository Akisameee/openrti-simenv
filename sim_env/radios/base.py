from enum import IntEnum
from typing import Annotated, Tuple

from hla import (
    HLAFixedRecord,
    HLARecordAnnotation,
    HLARecordFieldAnnotation,
    HLAinteger32BE,
)

from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin


class FrequencyBand(HLAFixedRecord, meta_field=HLARecordAnnotation()):
    freq_min: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]
    freq_max: Annotated[int, HLARecordFieldAnnotation(HLAinteger32BE)]

    @classmethod
    def empty(cls) -> "FrequencyBand":
        return cls.model_construct_fast(freq_min=0, freq_max=0)

    @classmethod
    def from_midpoint(cls, midpoint: float, bandwidth: float) -> "FrequencyBand":
        midpoint = int(midpoint)
        bandwidth = int(bandwidth)
        if bandwidth <= 0:
            return cls.empty()
        half_bandwidth = bandwidth // 2
        return cls.model_construct_fast(
            freq_min=midpoint - half_bandwidth,
            freq_max=midpoint + bandwidth - half_bandwidth,
        )

    def __tuple__(self) -> tuple[int, int]:
        return (self.freq_min, self.freq_max)

    def __str__(self) -> str:
        return str(self.__tuple__())

    @property
    def id(self) -> Tuple[int, int]:
        return self.__tuple__()

    @property
    def bandwidth(self) -> float:
        return float(max(0, self.freq_max - self.freq_min))

    @property
    def midpoint(self) -> float:
        return (self.freq_min + self.freq_max) / 2.0

    def overlaps(self, other: "FrequencyBand") -> bool:
        return self.freq_min < other.freq_max and self.freq_max > other.freq_min

    def __hash__(self) -> int:
        return hash(self.id)
    

class FreqHopTableType(NamedEnumMixin, IntEnum):
    LORENZ = 0
    MSEQ = 1