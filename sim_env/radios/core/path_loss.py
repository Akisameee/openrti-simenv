from pathlib import Path
import numpy as np
from numpy.typing import NDArray
from typing import Annotated
from .P2001 import bt_loss as bt_loss_p2001

npz_file = Path(__file__).resolve().parent / 'P2001.npz'
DigitalMaps: dict[str, NDArray] = {}
with np.load(npz_file) as DigitalMapsNpz:
    for k in DigitalMapsNpz.files:
        DigitalMaps[k] = DigitalMapsNpz[k].copy()
        DigitalMaps[k].flags.writeable = False

_DN_Median = DigitalMaps["DN_Median"]
_DN_SupSlope = DigitalMaps["DN_SupSlope"]
_DN_SubSlope = DigitalMaps["DN_SubSlope"]
_dndz_01 = DigitalMaps["dndz_01"]
_FoEs0p1 = DigitalMaps["FoEs0p1"]
_FoEs01 = DigitalMaps["FoEs01"]
_FoEs10 = DigitalMaps["FoEs10"]
_FoEs50 = DigitalMaps["FoEs50"]
_surfwv_50_fixed = DigitalMaps["surfwv_50_fixed"]
_TropoClim = DigitalMaps["TropoClim"]
_Esarain_Pr6 = DigitalMaps["Esarain_Pr6_v5"]
_Esarain_Mt = DigitalMaps["Esarain_Mt_v5"]
_Esarain_Beta = DigitalMaps["Esarain_Beta_v5"]
_data_h0 = DigitalMaps["h0"]

def bt_loss(
    d: Annotated[float, "km", "(2.1a)", "Distance from transmitter of i-th profile point"],
    h: Annotated[float, "m", "(2.1b)", "Height of i-th profile point (amsl)"],
    z: Annotated[int, "-", "(2.1c)", "Zone code at distance di from transmitter (1 = Sea, 3 = Coastal Land, 4 = Inland)"],
    GHz: Annotated[float, "GHz", "T.2.2.1", "Frequency"],
    Tpc: Annotated[float, "%", "T.2.2.1", "Percentage of average year for which the predicted basic transmission loss is not exceeded"],
    Phire: Annotated[float, "deg", "T.2.2.1", "Receiver longitude, positive to east"],
    Phirn: Annotated[float, "deg", "T.2.2.1", "Receiver latitude, positive to north"],
    Phite: Annotated[float, "deg", "T.2.2.1", "Transmitter longitude, positive to east"],
    Phitn: Annotated[float, "deg", "T.2.2.1", "Transmitter latitude, positive to north"],
    Hrg: Annotated[float, "m", "T.2.2.1", "Receiving antenna height above ground"],
    Htg: Annotated[float, "m", "T.2.2.1", "Transmitting antenna height above ground"],
    Grx: Annotated[float, "dBi", "T.2.2.1", "Receiving antenna gain in the direction of the ray to the transmitting antenna"],
    Gtx: Annotated[float, "dBi", "T.2.2.1", "Transmitting antenna gain in the direction of the ray to the receiving antenna"],
    FlagVp: Annotated[int, "-", "T.2.2.1", "Polarisation: 1 = vertical; 0 = horizontal"]
) -> Annotated[float, "dB", "-", "Predicted basic transmission loss"]:
    return bt_loss_p2001(
        d, h, z, GHz, Tpc, Phire, Phirn, Phite, Phitn, Hrg, Htg, Grx, Gtx, FlagVp,
        _DN_Median, _DN_SupSlope, _DN_SubSlope, _dndz_01,
        _FoEs0p1, _FoEs01, _FoEs10, _FoEs50,
        _surfwv_50_fixed,
        _TropoClim,
        _Esarain_Pr6, _Esarain_Mt, _Esarain_Beta, _data_h0
    )