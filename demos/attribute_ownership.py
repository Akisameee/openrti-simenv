from __future__ import annotations

import logging
import os
from pathlib import Path
import queue
import rti1516e
import struct
import threading
import time
from typing import Dict, Optional, Set

logging.basicConfig(
    level=logging.INFO,
    format='[%(threadName)s] %(message)s',
    datefmt='%H:%M:%S'
)

logging.info("当前加载的 rti1516e 模块: %s", getattr(rti1516e, "__file__", "UNKNOWN"))

RTI_URL = os.environ.get("OPENRTI_RTI_URL", "rti://localhost:14321")
FOM_PATH = Path(__file__).resolve().with_name("AttributeOwnershipFOM.xml")
UID_STRUCT = struct.Struct(">i")
POSITION_STRUCT = struct.Struct(">ddd")
INITIAL_UID = 1001
TRANSFERRED_POSITION = (31.5, 121.5, 150.0)


def encode_uid(value: int) -> bytes:
    return UID_STRUCT.pack(value)


def encode_position(lat: float, lon: float, alt: float) -> bytes:
    return POSITION_STRUCT.pack(lat, lon, alt)


def wait_until(
    rti: "rti1516e.RTIambassador",
    predicate,
    timeout: float,
    description: str,
    callback_step: float = 0.1,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        rti.evokeCallback(callback_step)
    raise TimeoutError(f"等待超时: {description}")


def pump_callbacks(
    rti: "rti1516e.RTIambassador",
    duration: float,
    callback_step: float = 0.05,
) -> None:
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        rti.evokeCallback(callback_step)


class OwnershipAmbassador:
    def __init__(self, federate_name: str, allow_position_release: bool) -> None:
        self.federate_name = federate_name
        self.allow_position_release = allow_position_release
        self.rti: Optional["rti1516e.RTIambassador"] = None
        self.handles: Dict[str, object] = {}

        self.discovered_object = None
        self.acquired_attributes: Set[object] = set()
        self.release_requested = threading.Event()
        self.ownership_report_events = {
            "uid": threading.Event(),
            "position": threading.Event(),
        }
        self.last_ownership_report: Dict[str, object] = {}
        self.last_uid: Optional[int] = None
        self.last_position: Optional[tuple[float, float, float]] = None

    def set_handles(self, entity_class, uid_handle, position_handle) -> None:
        self.handles = {
            "entity_class": entity_class,
            "uid": uid_handle,
            "position": position_handle,
        }

    def _attr_name(self, attr_handle) -> str:
        for name in ("uid", "position"):
            if self.handles.get(name) == attr_handle:
                return name
        return str(attr_handle)

    def _attr_names(self, attr_handles: Set[object]) -> str:
        return ", ".join(sorted(self._attr_name(attr_handle) for attr_handle in attr_handles))

    def discoverObjectInstance(self, theObject, theObjectClass, theObjectName, *args) -> None:
        self.discovered_object = theObject
        logging.info(
            "[%s] 发现对象实例: %s (%s)",
            self.federate_name,
            theObjectName,
            theObject,
        )

    def reflectAttributeValues(self, theObject, theAttributes, *args) -> None:
        parts = [f"[{self.federate_name}] 收到属性更新 -> 对象: {theObject}"]

        uid_handle = self.handles.get("uid")
        if uid_handle in theAttributes:
            self.last_uid = UID_STRUCT.unpack(theAttributes[uid_handle])[0]
            parts.append(f"uid={self.last_uid}")

        position_handle = self.handles.get("position")
        if position_handle in theAttributes:
            self.last_position = POSITION_STRUCT.unpack(theAttributes[position_handle])
            lat, lon, alt = self.last_position
            parts.append(f"position=({lat:.2f}, {lon:.2f}, {alt:.2f})")

        logging.info(", ".join(parts))

    def informAttributeOwnership(self, theObject, theAttribute, theOwner, *args) -> None:
        attr_name = self._attr_name(theAttribute)
        self.last_ownership_report[attr_name] = theOwner
        self.ownership_report_events[attr_name].set()
        logging.info(
            "[%s] 所有权查询结果: %s(%s) 由 %s 持有",
            self.federate_name,
            attr_name,
            theObject,
            theOwner,
        )

    def attributeIsNotOwned(self, theObject, theAttribute, *args) -> None:
        attr_name = self._attr_name(theAttribute)
        self.last_ownership_report[attr_name] = "NOT_OWNED"
        self.ownership_report_events[attr_name].set()
        logging.info(
            "[%s] 所有权查询结果: %s(%s) 当前无人持有",
            self.federate_name,
            attr_name,
            theObject,
        )

    def attributeIsOwnedByRTI(self, theObject, theAttribute, *args) -> None:
        attr_name = self._attr_name(theAttribute)
        self.last_ownership_report[attr_name] = "OWNED_BY_RTI"
        self.ownership_report_events[attr_name].set()
        logging.info(
            "[%s] 所有权查询结果: %s(%s) 当前由 RTI 持有",
            self.federate_name,
            attr_name,
            theObject,
        )

    def requestAttributeOwnershipRelease(self, theObject, candidateAttributes, theUserSuppliedTag, *args) -> None:
        self.release_requested.set()
        logging.info(
            "[%s] 收到所有权释放请求: %s(%s)",
            self.federate_name,
            self._attr_names(candidateAttributes),
            theObject,
        )

        if self.rti is None:
            raise RuntimeError("RTI ambassador 尚未绑定")

        releasable = set()
        if self.allow_position_release and self.handles["position"] in candidateAttributes:
            releasable.add(self.handles["position"])
        denied = set(candidateAttributes) - releasable

        if releasable:
            transferred = self.rti.attributeOwnershipDivestitureIfWanted(theObject, releasable)
            logging.info(
                "[%s] 已释放属性所有权: %s(%s)",
                self.federate_name,
                self._attr_names(set(transferred)),
                theObject,
            )
        if denied:
            self.rti.attributeOwnershipReleaseDenied(theObject, denied)
            logging.info(
                "[%s] 拒绝释放属性所有权: %s(%s)",
                self.federate_name,
                self._attr_names(denied),
                theObject,
            )

    def requestAttributeOwnershipAssumption(self, theObject, offeredAttributes, theUserSuppliedTag, *args) -> None:
        logging.info(
            "[%s] 收到属性所有权接管提议: %s(%s)",
            self.federate_name,
            self._attr_names(offeredAttributes),
            theObject,
        )

    def attributeOwnershipAcquisitionNotification(self, theObject, securedAttributes, *args) -> None:
        secured_attributes = set(securedAttributes)
        self.acquired_attributes |= secured_attributes
        logging.info(
            "[%s] 获取到属性所有权: %s(%s)",
            self.federate_name,
            self._attr_names(secured_attributes),
            theObject,
        )

    def attributeOwnershipUnavailable(self, theObject, theAttributes, *args) -> None:
        logging.warning(
            "[%s] 属性所有权不可用: %s(%s)",
            self.federate_name,
            self._attr_names(theAttributes),
            theObject,
        )

    def removeObjectInstance(self, theObject, *args) -> None:
        logging.info("[%s] 对象实例已移除: %s", self.federate_name, theObject)


def log_local_ownership(
    rti: "rti1516e.RTIambassador",
    federate_name: str,
    object_handle,
    uid_handle,
    position_handle,
) -> None:
    uid_owned = rti.isAttributeOwnedByFederate(object_handle, uid_handle)
    position_owned = rti.isAttributeOwnedByFederate(object_handle, position_handle)
    logging.info(
        "[%s] 本地所有权状态: uid=%s, position=%s",
        federate_name,
        uid_owned,
        position_owned,
    )


def query_ownership(
    rti: "rti1516e.RTIambassador",
    ambassador: OwnershipAmbassador,
    object_handle,
    attr_name: str,
) -> object:
    attr_handle = ambassador.handles[attr_name]
    ambassador.ownership_report_events[attr_name].clear()
    ambassador.last_ownership_report.pop(attr_name, None)
    rti.queryAttributeOwnership(object_handle, attr_handle)
    wait_until(
        rti,
        lambda: ambassador.ownership_report_events[attr_name].is_set(),
        timeout=5.0,
        description=f"{attr_name} 所有权查询返回",
    )
    return ambassador.last_ownership_report[attr_name]


def owner_flow(
    rti: "rti1516e.RTIambassador",
    ambassador: OwnershipAmbassador,
    uid_handle,
    position_handle,
) -> None:
    object_handle = rti.registerObjectInstance(ambassador.handles["entity_class"])
    ambassador.discovered_object = object_handle
    logging.info("[%s] 已注册对象实例: %s", ambassador.federate_name, object_handle)

    rti.updateAttributeValues(
        object_handle,
        {
            uid_handle: encode_uid(INITIAL_UID),
            position_handle: encode_position(30.0, 120.0, 100.0),
        },
        b"initial",
    )
    logging.info("[%s] 已写入初始属性", ambassador.federate_name)

    log_local_ownership(rti, ambassador.federate_name, object_handle, uid_handle, position_handle)
    query_ownership(rti, ambassador, object_handle, "uid")
    query_ownership(rti, ambassador, object_handle, "position")

    wait_until(
        rti,
        lambda: ambassador.release_requested.is_set(),
        timeout=10.0,
        description="Acquirer 发起 position 所有权请求",
    )
    wait_until(
        rti,
        lambda: not rti.isAttributeOwnedByFederate(object_handle, position_handle),
        timeout=10.0,
        description="Owner 失去 position 所有权",
    )

    log_local_ownership(rti, ambassador.federate_name, object_handle, uid_handle, position_handle)
    query_ownership(rti, ambassador, object_handle, "uid")
    query_ownership(rti, ambassador, object_handle, "position")

    try:
        rti.updateAttributeValues(
            object_handle,
            {position_handle: encode_position(35.0, 125.0, 180.0)},
            b"owner-should-fail",
        )
    except rti1516e.AttributeNotOwned:
        logging.info("[%s] position 所有权已转移，Owner 更新被正确拒绝", ambassador.federate_name)
    else:
        raise AssertionError("Owner 在失去 position 所有权后仍然可以更新属性")

    rti.updateAttributeValues(
        object_handle,
        {uid_handle: encode_uid(INITIAL_UID + 1000)},
        b"owner-still-has-uid",
    )
    logging.info("[%s] position 转移后仍能继续更新 uid", ambassador.federate_name)
    pump_callbacks(rti, 1.0)


def acquirer_flow(
    rti: "rti1516e.RTIambassador",
    ambassador: OwnershipAmbassador,
    uid_handle,
    position_handle,
) -> None:
    wait_until(
        rti,
        lambda: ambassador.discovered_object is not None,
        timeout=10.0,
        description="发现 OwnershipEntity 实例",
    )
    object_handle = ambassador.discovered_object

    wait_until(
        rti,
        lambda: ambassador.last_uid == INITIAL_UID and ambassador.last_position is not None,
        timeout=10.0,
        description="收到对象初始属性",
    )

    log_local_ownership(rti, ambassador.federate_name, object_handle, uid_handle, position_handle)
    query_ownership(rti, ambassador, object_handle, "uid")
    query_ownership(rti, ambassador, object_handle, "position")

    rti.attributeOwnershipAcquisition(object_handle, {position_handle}, b"take-position")
    logging.info("[%s] 已请求获取 position 所有权", ambassador.federate_name)

    wait_until(
        rti,
        lambda: position_handle in ambassador.acquired_attributes,
        timeout=10.0,
        description="Acquirer 获取 position 所有权",
    )
    if not rti.isAttributeOwnedByFederate(object_handle, position_handle):
        raise AssertionError("Acquirer 未成功获取 position 所有权")

    log_local_ownership(rti, ambassador.federate_name, object_handle, uid_handle, position_handle)
    query_ownership(rti, ambassador, object_handle, "uid")
    query_ownership(rti, ambassador, object_handle, "position")

    rti.updateAttributeValues(
        object_handle,
        {position_handle: encode_position(*TRANSFERRED_POSITION)},
        b"acquirer-updated-position",
    )
    logging.info("[%s] 获取所有权后成功更新 position", ambassador.federate_name)

    try:
        rti.updateAttributeValues(
            object_handle,
            {uid_handle: encode_uid(9999)},
            b"acquirer-should-fail",
        )
    except rti1516e.AttributeNotOwned:
        logging.info("[%s] 未持有 uid 所有权，Acquirer 更新被正确拒绝", ambassador.federate_name)
    else:
        raise AssertionError("Acquirer 在未持有 uid 所有权时仍然可以更新属性")

    pump_callbacks(rti, 1.0)


def federate_worker(
    role: str,
    federation_name: str,
    startup_barrier: threading.Barrier,
    error_queue: "queue.Queue[BaseException]",
) -> None:
    federate_name = f"Federate_{role.title()}"
    rti = rti1516e.RTIambassador()
    ambassador = OwnershipAmbassador(
        federate_name=federate_name,
        allow_position_release=(role == "owner"),
    )
    ambassador.rti = rti

    try:
        rti.connect(ambassador, "HLA_EVOKED", RTI_URL)
        logging.info("[%s] 已连接 RTI: %s", federate_name, RTI_URL)

        try:
            rti.createFederationExecution(federation_name, str(FOM_PATH))
            logging.info("[%s] 已创建联邦: %s", federate_name, federation_name)
        except rti1516e.FederationExecutionAlreadyExists:
            logging.info("[%s] 联邦已存在，直接加入: %s", federate_name, federation_name)

        rti.joinFederationExecution(federate_name, federation_name)
        logging.info("[%s] 已加入联邦: %s", federate_name, federation_name)

        entity_class = rti.getObjectClassHandle("OwnershipEntity")
        uid_handle = rti.getAttributeHandle(entity_class, "uid")
        position_handle = rti.getAttributeHandle(entity_class, "position")
        ambassador.set_handles(entity_class, uid_handle, position_handle)

        attr_set = {uid_handle, position_handle}
        rti.publishObjectClassAttributes(entity_class, attr_set)
        rti.subscribeObjectClassAttributes(entity_class, attr_set)
        logging.info("[%s] 已完成 OwnershipEntity 的发布/订阅", federate_name)

        startup_barrier.wait()

        if role == "owner":
            owner_flow(rti, ambassador, uid_handle, position_handle)
        else:
            acquirer_flow(rti, ambassador, uid_handle, position_handle)

        logging.info("[%s] demo 流程完成", federate_name)
    except BaseException as exc:
        try:
            startup_barrier.abort()
        except Exception:
            pass
        error_queue.put(exc)
        logging.exception("[%s] demo 执行失败", federate_name)
    finally:
        try:
            resign_action = rti1516e.DELETE_OBJECTS if role == "owner" else rti1516e.NO_ACTION
            rti.resignFederationExecution(resign_action)
            logging.info("[%s] 已退出联邦", federate_name)
        except Exception:
            pass


if __name__ == "__main__":
    federation_name = f"AttributeOwnershipDemo_{int(time.time())}"
    startup_barrier = threading.Barrier(2)
    error_queue: "queue.Queue[BaseException]" = queue.Queue()

    owner_thread = threading.Thread(
        target=federate_worker,
        name="Owner",
        args=("owner", federation_name, startup_barrier, error_queue),
    )
    acquirer_thread = threading.Thread(
        target=federate_worker,
        name="Acquirer",
        args=("acquirer", federation_name, startup_barrier, error_queue),
    )

    owner_thread.start()
    acquirer_thread.start()
    owner_thread.join()
    acquirer_thread.join()

    if not error_queue.empty():
        raise error_queue.get()

    logging.info("属性所有权 demo 执行完成，关键链路验证通过")
