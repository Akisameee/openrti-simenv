from .common import *

@register_message(MessageType.AlleyPosition)
class PositionMessage(Message):
    from_uid: int
    lon: float
    lat: float
    alt: float

class AirPositionMessage(PositionMessage):
    pass

class SurfacePositionMessage(PositionMessage):
    pass

class GroundPositionMessage(PositionMessage):
    pass
