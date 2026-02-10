from rti1516e import (
    ObjectClassHandle,
    RTIambassador,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle
)
import logging
from typing import Dict, Set, Tuple, List


class FederateAmbassador:
    def __init__(
        self,
        name: str,
        rtinode_address: str,
        logger: logging.Logger = None
    ):
        self.name = name
        self.rtinode_address = rtinode_address
        self.logger = logger or logging.getLogger(name)
        self.rti = RTIambassador()

        self.handles: Dict[str, AttributeHandle] = {}

        self.is_regulating: bool = False
        self.is_constrained: bool = False

        self.time_granted: bool = False
        self.time: float = 0.0

        self.sync_announced: bool = False
        self.sync_complete: bool = False

    # --- 同步点回调 ---
    def announceSynchronizationPoint(self, label: str, tag) -> None:
        self.logger.info(f"收到同步点公告: {label}")
        self.sync_announced = True

    def synchronizationPointRegistrationFailed(self, label: str, reason: str) -> None:
        self.logger.warning(f"同步点注册失败: {label} (原因: {reason})")

    def federationSynchronized(self, label: str, failed) -> None:
        self.logger.info(f"联邦已完成同步: {label}")
        self.sync_complete = True

    # --- 时间管理回调 ---
    def timeRegulationEnabled(self, time: float) -> None:
        self.is_regulating = True
        self.time = time

    def timeConstrainedEnabled(self, time: float) -> None:
        self.is_constrained = True
        self.time = time

    def timeAdvanceGrant(self, time: float) -> None:
        self.time_granted = True
        self.time = time

    # --- 对象管理回调 ---
    def discoverObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theObjectClass: ObjectClassHandle,
        theObjectName: str
    ) -> None:
        self.logger.info(f"发现实例: {theObject} (名称: {theObjectName})")

    def removeObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theTag: bytes,
        theReason: str,
        *args
    ) -> None:
        self.logger.info(f"对象被移除: {theObject}")

    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributes: Set[Tuple[AttributeHandle, bytes]],
        *args
    ) -> None:
        raise NotImplementedError("请在子类中实现 reflectAttributeValues 方法以处理接收的属性更新")

    # --- 接收交互回调 ---
    def receiveInteraction(
        self,
        interactionClass: InteractionClassHandle,
        theParameters: List[bytes],
        *args
    ) -> None:
        raise NotImplementedError("请在子类中实现 receiveInteraction 方法以处理接收的交互")
    
    # --- Python 接口 ---
    def connect(self) -> None:
        self.rti.connect(self, "HLA_EVOKED", self.rtinode_address)

    def run(self, until: float = None) -> None:
        raise NotImplementedError("请在子类中实现 run 方法以启动联邦运行循环")
    
    def run_step(self, interval: float = 0.1) -> None:
        raise NotImplementedError("请在子类中实现 run_step 方法以处理每个时间步的逻辑")
    
    def sync(self, label: str, approx_min_time: float = 0.1) -> None:
        try: self.rti.registerFederationSynchronizationPoint(label, b"")
        except Exception as e:
            self.logger.warning(f"同步点 {label} 已存在，继续等待其他联邦完成同步: {e}") 
        while not self.sync_announced: self.rti.evokeCallback(approx_min_time)
        self.rti.synchronizationPointAchieved(label)
        while not self.sync_complete: self.rti.evokeCallback(approx_min_time)