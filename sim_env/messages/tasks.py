from typing import Optional

from .common import *
from ..common import TaskType

@register_message(MessageType.Task)
class TaskMessage(Message):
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


