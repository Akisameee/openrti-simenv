from typing import Dict, Tuple, Any, Type

from .base import *

class PositionMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "M.81",
        ProtocolType.LINK16: "J2.2"
    }
    _message_key_map: ClassVar[Dict[ProtocolType, Tuple[str, str]]] = {
        ProtocolType.LINK11: [
            ("from_uid", "uid"),
            ("lon", "longitude"),
            ("lat", "latitude"),
            ("alt", "altitude")
        ],
        ProtocolType.LINK16: [
            ("from_uid", "uid"),
            ("lon", "longitude"),
            ("lat", "latitude"),
            ("alt", "altitude"),
        ]
    }
    from_uid: int
    lon: float
    lat: float
    alt: float

    def to_payload(self, protocol_type: ProtocolType) -> Dict[str, Any]:
        return self._message_type_map[protocol_type], {
            "uid": self.from_uid,
            "longitude": self.lon,
            "latitude": self.lat,
            "altitude": self.alt,
        }
    
    def from_payload(
        cls: Type["PositionMessage"],
        protocol_type: ProtocolType,
        message_type_name: str,
        payload: Dict[str, Any],
    ) -> "PositionMessage":
        return cls(
            from_uid=payload["uid"],
            lon=payload["longitude"],
            lat=payload["latitude"],
            alt=payload["altitude"],
        )
    
class AirPositionMessage(PositionMessage):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "M.82",
        ProtocolType.LINK16: "J2.2"
    }

class SurfacePositionMessage(PositionMessage):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "M.83",
        ProtocolType.LINK16: "J2.3"
    }

class GroundPositionMessage(PositionMessage):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.LINK11: "M.81",
        ProtocolType.LINK16: "J2.6"
    }