from enum import Enum

from sim_env.mobility import *
from sim_env.utils import *

class FreqHopTableType(NamedEnum):
    LORENZ = "lorenz"
    MSEQ = "mseq"