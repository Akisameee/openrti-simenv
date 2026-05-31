from typing import Dict, Tuple, Any, Type

from .base import *

class TaskMessage(Message):
    _message_type_map: ClassVar[Dict[ProtocolType, str]] = {
        ProtocolType.Link11: "M.86D",
        ProtocolType.Link16: "J12.0"
    }
    _message_key_map: ClassVar[Dict[ProtocolType, Tuple[str, str]]] = {
        ProtocolType.Link11: [
            ("tid", "tid"),
            ("exec_uid", "exec_uid"),
            ("target_uid", "target_uid"),
            ("task_type", "task_type"),
            ("lon", "longitude"),
            ("lat", "latitude"),
            ("alt", "altitude"),
        ],
        ProtocolType.Link16: [
            ("tid", "tid"),
            ("exec_uid", "exec_uid"),
            ("target_uid", "target_uid"),
            ("task_type", "task_type"),
            ("lon", "longitude"),
            ("lat", "latitude"),
            ("alt", "altitude"),
        ]
    }
    tid: int
    exec_uid: int
    target_uid: int
    task_type: TaskType
    lon: float
    lat: float
    alt: float
    freq: Optional[float] = None
    recon: Optional[float] = None
    strike: Optional[float] = None
    jam: Optional[float] = None
    comm: Optional[float] = None

    def to_payload(self, protocol_type: ProtocolType) -> Dict[str, Any]:
        payload_dict = {
            "tid": self.tid,
            "exec_uid": self.exec_uid,
            "target_uid": self.target_uid,
            "task_type": self.task_type.value,
            "target_longitude": self.lon,
            "target_latitude": self.lat,
            "target_altitude": self.alt
        }
        if self.freq is not None:
            payload_dict["target_modulation"] = self.freq
        return self._message_type_map[protocol_type], payload_dict
    
    @classmethod
    def from_payload(
        cls: Type["TaskMessage"],
        protocol_type: ProtocolType,
        message_type_name: str,
        payload: Dict[str, Any],
    ) -> "TaskMessage":
        return cls(
            tid=payload["tid"],
            exec_uid=payload["exec_uid"],
            target_uid=payload["target_uid"],
            task_type=TaskType(payload["task_type"]),
            lon=payload["target_longitude"],
            lat=payload["target_latitude"],
            alt=payload["target_altitude"],
            freq=payload.get("target_frequency", None),
        )


