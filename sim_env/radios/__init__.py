from .common import (
    FrequencyBand,
    FreqHopTableType,
    ModulationType,
)

from .devices import (
    EmbeddedRadioDevice,
    EmbeddedSystem,
    RadioDeviceHandler,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)

from .patterns import (
    AntennaPatternTypeEnum32,
    AntennaPatternVariantStruct,
    BeamAntennaStruct,
    OmniAntennaStruct,
    ReferenceSystemEnum8,
    SphericalHarmonicAntennaStruct,
)

from .manager import (
    RadioManager
)

from .path import (
    RadioPath,
    RadioPathHandler,
)

from .handlers import (
    PendingRadioSignal,
    RadioSignalHandler,
)

from .frequency import (
    FrequencyRange,
    FrequencyHopTable,
    LorenzFreqHopTable,
    MSeqFreqHopTable,
    FixedFrequencyBandSource
)

def numba_warm_up() -> None:
    from ..schemas import SimulationConfig
    from ..geos import AsterGDEMQuerier
    from ..mobility import Position
    from .core import calculate_ber, calculate_success_probability
    querier = AsterGDEMQuerier()
    radio_manager = RadioManager(querier, SimulationConfig())
    radio_manager.get_path_loss(
        Position(118.5, 25.5, querier.query_point(118.5, 25.5)),
        Position(118.6, 25.6, querier.query_point(118.6, 25.6)),
    )
    calculate_ber(10.0, int(ModulationType.QPSK.value), ModulationType.QPSK.spectral_efficiency)
    calculate_success_probability(
        10.0,
        int(ModulationType.QPSK.value),
        ModulationType.QPSK.spectral_efficiency,
        1024,
        0,
    )



__all__ = [
    "EmbeddedSystem",
    "EmbeddedRadioDevice",
    "AntennaPatternTypeEnum32",
    "AntennaPatternVariantStruct",
    "BeamAntennaStruct",
    "OmniAntennaStruct",
    "RadioReceiver",
    "RadioDeviceHandler",
    "RadioTransmitter",
    "ReferenceSystemEnum8",
    "SphericalHarmonicAntennaStruct",
    "FreqHopTableType",
    "ModulationType",
    "RadioPath",
    "RadioPathHandler",
    "RadioManager",
    "PendingRadioSignal",
    "RadioSignalHandler",
    "RadioReceiverHandler",
    "RadioTransmitterHandler",
    "FrequencyBand",
    "FrequencyRange",
    "FrequencyHopTable",
    "LorenzFreqHopTable",
    "MSeqFreqHopTable",
    "FixedFrequencyBandSource"
]
