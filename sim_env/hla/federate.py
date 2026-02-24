from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,
    RTIambassador,

    FederationExecutionAlreadyExists,
    DELETE_OBJECTS
)
import logging
import multiprocessing
from pathlib import Path
from typing import Dict, Optional, Set, Tuple, List, Type, Any, Union

from .object import HLAObject


def _federate_worker(cls: Type["HLAFederate"], args: Any, kwargs: Any) -> None:
    federate = cls(*args, **kwargs)
    federate._run()


class HLAFederate:
    def __init__(
        self,
        name: str,
        rtinode_address: str,
    ):
        self.name = name
        self.rtinode_address = rtinode_address
        self.rti = RTIambassador()

        self.handle: FederateHandle = None
        self.handles: Dict[str, AttributeHandle] = {}

        self.time_regulating: bool = False
        self.time_constrained: bool = False

        self.time_granted: bool = False
        self.time: float = 0.0

        self.sync_announced: bool = False
        self.sync_complete: bool = False

    # --- 同步点回调 ---
    def announceSynchronizationPoint(self, label: str, tag) -> None:
        logging.info(f"收到同步点公告: {label}")
        self.sync_announced = True

    def synchronizationPointRegistrationFailed(self, label: str, reason: str) -> None:
        logging.warning(f"同步点注册失败: {label} (原因: {reason})")

    def synchronizationPointRegistrationSucceeded(self, label: str) -> None:
        logging.info(f"同步点注册成功: {label}")

    def federationSynchronized(self, label: str, failed) -> None:
        logging.info(f"联邦已完成同步: {label}")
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
        self.rti.resignFederationExecution(DELETE_OBJECTS)

    def register_sync_point(
        self,
        label: str,
        federates: Set[FederateHandle] = None,
    ) -> None:
        if federates is None:
            self.rti.registerFederationSynchronizationPoint(label, b"")
        else:
            self.rti.registerFederationSynchronizationPoint(label, b"", federates)

    def wait_sync_point(
        self,
        label: str,
        approx_min_time: float = 0.1
    ) -> None:
        while not self.sync_announced: self.rti.evokeCallback(approx_min_time)
        self.sync_announced = False
        self.rti.synchronizationPointAchieved(label)
        while not self.sync_complete: self.rti.evokeCallback(approx_min_time)
        self.sync_complete = False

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
                    publish_attributes = set(object_cls._attr_handles.values())
                else:
                    publish_attributes = set(object_cls._attr_handles[publish_attributes])
            else:
                publish_attributes = set(
                    handle for name, handle in object_cls._attr_handles.items()
                    if name in publish_attributes
                )
            self.rti.publishObjectClassAttributes(cls_handle, publish_attributes)
        if subscribe_attributes:
            if isinstance(subscribe_attributes, str):
                if subscribe_attributes == '*':
                    subscribe_attributes = set(object_cls._attr_handles.values())
                else:
                    subscribe_attributes = set(object_cls._attr_handles[subscribe_attributes])
            else:
                subscribe_attributes = set(
                    handle for name, handle in object_cls._attr_handles.items()
                    if name in subscribe_attributes
                )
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

    def _run(self, *args, **kwargs) -> None:
        raise NotImplementedError("请在子类中实现 _run 方法")

    @classmethod
    def run(cls, *args: Any, **kwargs: Any) -> multiprocessing.Process:
        process = multiprocessing.Process(
            target=_federate_worker,
            args=(cls, args, kwargs),
            daemon=True,
            name=kwargs.get("name")
        )
        return process