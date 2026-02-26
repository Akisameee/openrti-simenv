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
from typing import Dict, Optional, Set, Tuple, List, Type, Any, Union, Protocol, TypeVar, runtime_checkable

from .object import HLAObject


def _federate_worker(cls: Type["HLAFederate"], args: Any, kwargs: Any) -> None:
    try:
        federate = cls(*args, **kwargs)
        federate._run()
    except Exception as e:
        logging.error(f"运行错误: {e}")
    finally:
        try:
            federate.resign()
            logging.info(f"已退出联邦")
        except Exception as e:
            logging.error(f"退出联邦错误: {e}")


T = TypeVar("T") 

@runtime_checkable
class ObjectHandler(Protocol[T]):
    def __getitem__(self, key: ObjectInstanceHandle) -> Optional[T]: ...
    def __setitem__(self, key: ObjectInstanceHandle, value: Optional[T]) -> None: ...
    def __contains__(self, key: object) -> bool: ...
    def __delitem__(self, key: ObjectInstanceHandle) -> None: ...
    def on_discover(self, handle: ObjectInstanceHandle, name: str): ...
    def on_remove(self, handle: ObjectInstanceHandle): ...
    def on_reflect(self, handle: ObjectInstanceHandle, attr_values: Set[Tuple[AttributeHandle, bytes]]): ...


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

        self._handlers: Dict[ObjectClassHandle, ObjectHandler[Any]] = {}
        self._instance_to_handler: Dict[ObjectInstanceHandle, ObjectHandler[Any]] = {}

    # --- 同步点回调 ---
    def announceSynchronizationPoint(self, label: str, tag) -> None:
        logging.info(f"收到同步点公告: {label}")
        self.sync_announced = True

    def synchronizationPointRegistrationFailed(self, label: str, tag: str) -> None:
        logging.warning(f"同步点注册失败: {label}")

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
        *args
    ) -> None:
        handler = self._handlers.get(theObjectClass)
        if handler is not None:
            self._instance_to_handler[theObject] = handler
            handler.on_discover(theObject, theObjectInstanceName)
        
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
        handler = self._instance_to_handler.get(theObject)
        if handler is not None:
            handler.on_remove(theObject)

    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributeValues: Dict[AttributeHandle, bytes],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReflectInfo: Dict
    ) -> None:
        handler = self._instance_to_handler.get(theObject)
        if handler is not None:
            handler.on_reflect(theObject, theAttributeValues)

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
    ) -> None: ...

    # --- Python 接口 ---
    def add_handler(self, class_handle: ObjectClassHandle, handler: ObjectHandler[Any]) -> None:
        self._handlers[class_handle] = handler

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
        wait: bool = True,
        approx_min_time: float = 0.01
    ) -> None:
        self.time_granted = False
        self.rti.timeAdvanceRequest(target_time)
        if wait:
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