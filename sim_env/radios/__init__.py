from .antenna import (
    AntennaType,
    Antenna,
    ensure_antenna_indices,
)

from .base import (
    FrequencyBand,
    FreqHopTableType,
)

from .manager import (
    RadioManager
)

from .handlers import (
    RadioEmissionHandler,
)

from .frequency import (
    FrequencyRange,
    FrequencyHopTable,
    LorenzFreqHopTable,
    MSeqFreqHopTable,
    FixedFrequencyBandSource
)

def numba_warm_up() -> None:
    from ..geos import AsterGDEMQuerier
    from ..mobility import Position
    querier = AsterGDEMQuerier()
    radio_manager = RadioManager(querier)
    radio_manager.get_path_loss(
        Position(118.5, 25.5, querier.query_point(118.5, 25.5)),
        Position(118.6, 25.6, querier.query_point(118.6, 25.6)),
    )



__all__ = [
    "AntennaType",
    "Antenna",
    "ensure_antenna_indices",
    "FreqHopTableType",
    "RadioManager",
    "RadioEmissionHandler",
    "FrequencyBand",
    "FrequencyRange",
    "FrequencyHopTable",
    "LorenzFreqHopTable",
    "MSeqFreqHopTable",
    "FixedFrequencyBandSource"
]
