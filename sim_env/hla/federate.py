from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,
    RTIambassador,

    FederationExecutionAlreadyExists
)
import logging
import multiprocessing
from pathlib import Path
from typing import Dict, Optional, Set, Tuple, List, Type, Any, Union

from .object import HLAObject


class HLAFederate:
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

        self.time_regulating: bool = False
        self.time_constrained: bool = False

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
        self.time_regulating = True
        self.time = time

    def timeConstrainedEnabled(self, time: float) -> None:
        self.time_constrained = True
        self.time = time

    def timeAdvanceGrant(self, time: float) -> None:
        self.time_granted = True
        self.time = time

    # --- 对象管理回调 ---
    def discoverObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theObjectClass: ObjectClassHandle,
        theObjectInstanceName: str,
        producingFederate: FederateHandle
    ) -> None:
        raise NotImplementedError("请在子类中实现 discoverObjectInstance 方法以处理新发现的对象实例")

    def removeObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theRemoveInfo: Dict
    ) -> None:
        raise NotImplementedError("请在子类中实现 removeObjectInstance 方法以处理对象实例的移除") 

    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributeValues: Set[Tuple[AttributeHandle, bytes]],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReflectInfo: Dict
    ) -> None:
        raise NotImplementedError("请在子类中实现 reflectAttributeValues 方法以处理接收的属性更新")

    # --- 接收交互回调 ---
    def receiveInteraction(
        self,
        theInteraction: InteractionClassHandle,
        theParameterValues: Dict[AttributeHandle, bytes],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReceiveInfo: Dict
    ) -> None:
        raise NotImplementedError("请在子类中实现 receiveInteraction 方法以处理接收的交互")
    
    # --- Python 接口 ---
    def connect(self) -> None:
        self.rti.connect(self, "HLA_EVOKED", self.rtinode_address)

    def create_federation(self, federation_name: str, fom_path: Path) -> None:
        self.rti.createFederationExecution(federation_name, fom_path)

    def join_federation(self, federation_name: str) -> FederateHandle:
        return self.rti.joinFederationExecution(self.name, federation_name)

    def resign(self) -> None:
        self.rti.resignFederationExecution("DELETE_OBJECTS")
    
    def sync(
        self,
        label: str,
        federates: Set[FederateHandle] = None,
        approx_min_time: float = 0.1
    ) -> None:
        try: self.rti.registerFederationSynchronizationPoint(label, b"", federates)
        except Exception as e:
            self.logger.warning(f"同步点 {label} 已存在，继续等待其他联邦完成同步: {e}") 
        while not self.sync_announced: self.rti.evokeCallback(approx_min_time)
        self.rti.synchronizationPointAchieved(label)
        while not self.sync_complete: self.rti.evokeCallback(approx_min_time)

    def time_advance(
        self,
        target_time: float,
        approx_min_time: float = 0.01
    ) -> None:
        self.time_granted = False
        self.rti.timeAdvanceRequest(target_time)
        while not self.time_granted: self.rti.evokeCallback(approx_min_time)

    def evoke_all_callbacks(self) -> None:
        while True:
            remaining = self.rti.evokeCallback(0)
            if not remaining: break

    def enable_time_regulation(self, lookahead: float, approx_min_time: float = 0.01) -> None:
        self.rti.enableTimeRegulation(lookahead)
        while not self.time_regulating: self.rti.evokeCallback(approx_min_time)

    def enable_time_constrained(self, approx_min_time: float = 0.01) -> None:
        self.rti.enableTimeConstrained()
        while not self.time_constrained: self.rti.evokeCallback(approx_min_time)

    def register_object_cls(
        self,
        object_cls: Type[HLAObject],
        publish_attributes: Optional[Union[str, Set[str]]] = None,
        subscribe_attributes: Optional[Union[str, Set[str]]] = None
    ) -> None:
        cls_handle = object_cls.rti_register(self.rti)
        if publish_attributes:
            if isinstance(publish_attributes, str):
                if publish_attributes == '*':
                    publish_attributes = set(object_cls._attr_handles.keys())
                else:
                    publish_attributes = {publish_attributes}
            else:
                publish_attributes = set(publish_attributes)
            self.rti.publishObjectClassAttributes(cls_handle, publish_attributes)
        if subscribe_attributes:
            if isinstance(subscribe_attributes, str):
                if subscribe_attributes == '*':
                    subscribe_attributes = set(object_cls._attr_handles.keys())
                else:
                    subscribe_attributes = {subscribe_attributes}
            else:
                subscribe_attributes = set(subscribe_attributes)
            self.rti.subscribeObjectClassAttributes(cls_handle, subscribe_attributes)

    def register_object_instance(
        self,
        object_instance: HLAObject,
    ) -> HLAObject:
        object_instance_handle = self.rti.registerObjectInstance(object_instance._handle)
        object_instance._instance_handle = object_instance_handle
        self.update_attr(
            object_instance,
            
        )
        return object_instance

    def update_attr(
        self,
        instance: HLAObject,
        attributes: Dict[str, Any]
    ) -> None:
        self.rti.updateAttributeValues(
            instance._handle
        )

    @classmethod
    def run(cls, *args: Any, **kwargs: Any) -> multiprocessing.Process:
        def federate_worker():
            federate = cls(*args, **kwargs)
            federate.run()
        process = multiprocessing.Process(target=federate_worker, daemon=True, name=kwargs.get("name"))
        return process