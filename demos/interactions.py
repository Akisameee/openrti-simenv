from typing import List
import rti1516e
import time
import random
import struct
import threading
import multiprocessing
import inspect
import logging

logging.basicConfig(
    level=logging.INFO,
    format='[%(processName)s] %(message)s',
    datefmt='%H:%M:%S'
)

class MyFederateAmbassador:
    def __init__(self, federate_name):
        self.federate_name = federate_name
        self.handles = {}
        self.is_regulating = False
        self.is_constrained = False
        self.time_granted = False
        self.granted_time = 0.0
        self.sync_announced = False
        self.sync_complete = False

    def set_handles(self, attr_handles, interaction_handles):
        self.handles.update(attr_handles)
        self.handles.update(interaction_handles)

    # --- 同步点回调 ---
    def announceSynchronizationPoint(self, label, tag):
        logging.info("收到同步点公告: %s", label)
        self.sync_announced = True

    def synchronizationPointRegistrationSucceeded(self, label):
        logging.info("同步点注册成功: %s", label)

    def synchronizationPointRegistrationFailed(self, label: str, reason: str) -> None:
        logging.warning("同步点注册失败: %s (原因: %s)", label, reason)

    def federationSynchronized(self, label, failed):
        logging.info("联邦已完成同步: %s", label)
        self.sync_complete = True

    # --- 时间管理回调 ---
    def timeRegulationEnabled(self, time):
        self.is_regulating = True
        self.granted_time = time

    def timeConstrainedEnabled(self, time):
        self.is_constrained = True
        self.granted_time = time

    def timeAdvanceGrant(self, time):
        self.granted_time = time
        self.time_granted = True

    # --- 对象管理回调 ---
    def discoverObjectInstance(self, theObject, theObjectClass, theObjectName):
        logging.info("发现实例: %s (名称: %s)", theObject, theObjectName)

    def removeObjectInstance(self, theObject, theTag, theReason, *args):
        logging.info("对象被移除: %s", theObject)

    def reflectAttributeValues(self, theObject, theAttributes, *args):
        # 增加对 uid 的解析显示
        msg = f"收到更新 -> 实例: {theObject}"
        
        # 解析新合并的 Position 属性 (Fixed Record)
        if self.handles.get('position') in theAttributes:
            raw_data = theAttributes[self.handles['position']]
            # HLAfixedRecord 按照 Lat, Lon, Alt 顺序排列，每个是 8 字节 double
            # ">ddd" 表示大端字节序的三个 double
            lat, lon, alt = struct.unpack(">ddd", raw_data)
            msg += f", 位置: (Lat:{lat:.2f}, Lon:{lon:.2f}, Alt:{alt:.2f})"
        
        if self.handles.get('uid') in theAttributes:
            uid = struct.unpack(">i", theAttributes[self.handles['uid']])[0]
            msg += f", UID: {uid}"
            
        logging.info(msg)

    # --- 新增：接收交互回调 ---
    def receiveInteraction(self, interactionClass, theParameters, *args):
        if interactionClass == self.handles.get('Packet'):
            from_uid = struct.unpack(">i", theParameters[self.handles['from_uid']])[0]
            # 解析数组 (前4字节是长度)
            to_uids_raw = theParameters[self.handles['to_uids']]
            count = struct.unpack(">I", to_uids_raw[:4])[0]
            to_uids = struct.unpack(f">{count}i", to_uids_raw[4:])
            
            payload = theParameters[self.handles['payload']].decode('utf-8')
            
            logging.info("收到 Packet 来自: %s, 目标: %s, 内容='%s'", from_uid, to_uids, payload)

def encode_hla_int32_array(int_list):
    """编码 HLA 变长数组: [4字节Count][N*4字节数据]"""
    count = len(int_list)
    return struct.pack(">I", count) + struct.pack(f">{count}i", *int_list)

def federate_worker(
    fed_name: str,
    start_lat: float,
    uid_list: List[int],
    barrier: threading.Barrier
):
    rti = rti1516e.RTIambassador()
    ambassador = MyFederateAmbassador(fed_name)
    SYNC_LABEL = "ReadyToRun"

    try:
        # 连接与加入
        rti.connect(ambassador, "HLA_EVOKED", "rti://localhost:14321")
        logging.info("等待其他进程启动...")
        barrier.wait()
        try:
            rti.createFederationExecution("MySimulation", "./demos/MyFOM.xml")
        except rti1516e.FederationExecutionAlreadyExists:
            pass
        rti.joinFederationExecution(fed_name, "MySimulation")
        
        # 获取句柄
        entity_class = rti.getObjectClassHandle("BaseEntity")
        attr_h = {
            'position': rti.getAttributeHandle(entity_class, "position"),
            'uid': rti.getAttributeHandle(entity_class, "uid")
        }
        rti.publishObjectClassAttributes(entity_class, set(attr_h.values()))
        rti.subscribeObjectClassAttributes(entity_class, set(attr_h.values()))

        packet_class = rti.getInteractionClassHandle("Packet")
        inter_h = {
            'Packet': packet_class,
            'from_uid': rti.getParameterHandle(packet_class, "from_uid"),
            'to_uids': rti.getParameterHandle(packet_class, "to_uids"),
            'next_uid': rti.getParameterHandle(packet_class, "next_uid"),
            'cast_type': rti.getParameterHandle(packet_class, "cast_type"),
            'payload': rti.getParameterHandle(packet_class, "payload")
        }
        rti.publishInteractionClass(packet_class)
        rti.subscribeInteractionClass(packet_class)
        ambassador.set_handles(attr_h, inter_h)
        
        # 注册实例
        my_instances = []
        for uid_val in uid_list:
            handle = rti.registerObjectInstance(entity_class)
            print(handle)
            print(struct.unpack(">Q", handle.encode())[0])
            rti.updateAttributeValues(handle, {attr_h['uid']: struct.pack(">i", uid_val)}, b"")
            my_instances.append((handle, uid_val))
        
        # 启用时间管理
        rti.enableTimeConstrained()
        while not ambassador.is_constrained: rti.evokeCallback(0.1)
        rti.enableTimeRegulation(0.001)
        while not ambassador.is_regulating: rti.evokeCallback(0.1)
        
        try: rti.registerFederationSynchronizationPoint(SYNC_LABEL, b"")
        except: pass
        while not ambassador.sync_announced: rti.evokeCallback(0.1)
        rti.synchronizationPointAchieved(SYNC_LABEL)
        while not ambassador.sync_complete: rti.evokeCallback(0.1)

        # 仿真循环
        current_time = ambassador.granted_time
        for i in range(21): # 运行 20 秒
            while True:
                remaining = rti.evokeCallback(0)
                if not remaining: break
            target_time = current_time + 1.0

            # 业务逻辑 A: 更新位置
            for obj_handle, uid_val in my_instances:
                lat = start_lat + (i * 0.01)
                lon = 120.0 + (i * 0.01)
                alt = 100.0
                pos_bytes = struct.pack(">ddd", lat, lon, alt)
                time.sleep(random.uniform(0.01, 0.1))
                rti.updateAttributeValues(obj_handle, {attr_h['position']: pos_bytes}, b"", target_time)
                logging.info("已推进到 %.1fs, 更新纬度至: %.4f", current_time, lat)

            # 业务逻辑 B: 每 5 秒发送 Interaction
            if int(target_time) > 0 and int(target_time) % 5 == 0:
                for _, uid_val in my_instances:
                    # 计算邻居 UID (0-9 循环)
                    target_1 = (uid_val + 1) % 10
                    target_2 = (uid_val - 1) % 10
                    
                    param_values = {
                        inter_h['from_uid']: struct.pack(">i", uid_val),
                        inter_h['to_uids']: encode_hla_int32_array([target_1, target_2]),
                        inter_h['next_uid']: struct.pack(">i", target_1), # 示例
                        inter_h['cast_type']: struct.pack(">i", 1),       # 假设 1 是某枚举
                        inter_h['payload']: f"Hello from {uid_val} at {target_time}s".encode('utf-8')
                    }
                    rti.sendInteraction(packet_class, param_values, b"", target_time + 0.1)
                    logging.info(
                        "Unit %s 在 %ss 发送了 Packet 给 %s 和 %s",
                        uid_val, target_time, target_1, target_2
                    )

            ambassador.time_granted = False
            rti.timeAdvanceRequest(target_time)
            while not ambassador.time_granted:
                rti.evokeCallback(0)
            current_time = ambassador.granted_time

    except Exception as e:
        logging.error("运行错误: %s", e)
    finally:
        try:
            rti.resignFederationExecution(rti1516e.DELETE_OBJECTS)
            logging.info("已退出联邦")
        except: pass

if __name__ == "__main__":
    configs = [
        ("Federate_A", 30.0, [0, 1, 2]),
        ("Federate_B", 40.0, [3, 4, 5]),
        ("Federate_C", 50.0, [6, 7, 8])
    ]
    
    sync_barrier = multiprocessing.Barrier(len(configs))
    processes: List[multiprocessing.Process] = []
    for name, lat, uids in configs:
        process = multiprocessing.Process(target=federate_worker, args=(name, lat, uids, sync_barrier), name=name)
        process.start()
        processes.append(process)
    
    for process in processes:
        process.join()
    logging.info("全联邦仿真结束")
