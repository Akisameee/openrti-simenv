from enum import IntEnum

from sim_env.mobility import *
from sim_env.utils import NamedEnumMixin

class FreqHopTableType(NamedEnumMixin, IntEnum):
    LORENZ = 0
    MSEQ = 1