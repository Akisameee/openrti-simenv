import rti1516e
import time
import random
import struct
import threading
import logging

logging.basicConfig(
    level=logging.INFO,
    format='[%(threadName)s] %(message)s',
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
        # 同步点标记
        self.sync_announced = False
        self.sync_complete = False

    def set_handles(self, lat, lon, alt):
        self.handles['lat'] = lat
        self.handles['lon'] = lon
        self.handles['alt'] = alt

    # --- 同步点回调 ---
    def announceSynchronizationPoint(self, label, tag):
        logging.info("[%s] 收到同步点公告: %s", self.federate_name, label)
        self.sync_announced = True

    def federationSynchronized(self, label, failed):
        logging.info("[%s] 联邦已完成同步: %s", self.federate_name, label)
        self.sync_complete = True

    def synchronizationPointRegistrationSucceeded(self, label):
        logging.info("[%s] 同步点注册成功: %s", self.federate_name, label)

    def synchronizationPointRegistrationFailed(self, label, reason):
        logging.info("[%s] 同步点注册失败: %s, 原因: %s", self.federate_name, label, reason)

    # --- 时间管理回调 ---
    def timeRegulationEnabled(self, time):
        self.is_regulating = True
        self.granted_time = time
        logging.info("[%s] 时间调节启用，当前时间: %s", self.federate_name, time)

    def timeConstrainedEnabled(self, time):
        self.is_constrained = True
        self.granted_time = time
        logging.info("[%s] 时间受限启用，当前时间: %s", self.federate_name, time)

    def timeAdvanceGrant(self, time):
        self.granted_time = time
        self.time_granted = True

    # --- 对象管理回调 ---
    def discoverObjectInstance(self, theObject, theObjectClass, theObjectName):
        logging.info("[%s] 发现实例: %s (名称: %s)", self.federate_name, theObject, theObjectName)

    def removeObjectInstance(self, theObject, theTag, theReason, *args):
        logging.info("[%s] 对象被移除: %s", self.federate_name, theObject)

    def reflectAttributeValues(self, theObject, theAttributes, *args):
        if self.handles.get('lat') in theAttributes:
            lat = struct.unpack(">d", theAttributes[self.handles['lat']])[0]
            logging.info("[%s] 收到更新 -> 对象: %s, 纬度: %.2f", self.federate_name, theObject, lat)

def federate_worker(fed_name, start_lat):
    rti = rti1516e.RTIambassador()
    ambassador = MyFederateAmbassador(fed_name)
    SYNC_LABEL = "ReadyToRun"

    try:
        # 1. 连接与加入
        rti.connect(ambassador, "HLA_EVOKED", "")
        try:
            rti.createFederationExecution("MySimulation", "./demos/MyFOM.xml")
        except rti1516e.FederationExecutionAlreadyExists:
            pass
        rti.joinFederationExecution(fed_name, "MySimulation")
        
        # 2. 句柄与发布订阅
        entity_class = rti.getObjectClassHandle("BaseEntity")
        lat_h = rti.getAttributeHandle(entity_class, "Lat")
        lon_h = rti.getAttributeHandle(entity_class, "Lon")
        alt_h = rti.getAttributeHandle(entity_class, "Alt")
        ambassador.set_handles(lat_h, lon_h, alt_h)
        
        attr_set = {lat_h, lon_h, alt_h}
        rti.publishObjectClassAttributes(entity_class, attr_set)
        rti.subscribeObjectClassAttributes(entity_class, attr_set)

        # 3. 注册同步点 (只需一个成员注册，这里尝试注册，失败也无所谓)
        try:
            rti.registerFederationSynchronizationPoint(SYNC_LABEL, b"")
        except:
            pass

        # 4. 注册实例 (在时间管理之前)
        obj_instance = rti.registerObjectInstance(entity_class)

        # 5. 启用时间管理
        rti.enableTimeConstrained()
        rti.enableTimeRegulation(1.0) # Lookahead
        while not (ambassador.is_regulating and ambassador.is_constrained):
            rti.evokeCallback(0.1)

        # 6. 等待全联邦同步 (关键！)
        # 等待看到同步点公告
        while not ambassador.sync_announced:
            rti.evokeCallback(0.1)
        # 告知 RTI 我已准备好
        rti.synchronizationPointAchieved(SYNC_LABEL)
        # 等待所有人都 Achieved
        while not ambassador.sync_complete:
            rti.evokeCallback(0.1)

        # 7. 仿真循环
        current_time = ambassador.granted_time
        step_size = 1.0
        
        for i in range(20): # 运行 20 步，即仿真 2 秒钟
            target_time = current_time + step_size
            ambassador.time_granted = False
            
            # A. 请求进入下一个 0.1s
            rti.timeAdvanceRequest(target_time)

            # B. 等待 RTI 准许 (此时线程会卡住，直到所有人都准备好)
            while not ambassador.time_granted:
                rti.evokeCallback(0.01) # 高频推进时，回调检测也可以快一点

            current_time = ambassador.granted_time
            
            # C. 准许后，更新位置 (业务逻辑)
            lat = start_lat + (i * 0.01) # 纬度微调
            time.sleep(random.uniform(0.01, 0.2)) # 模拟计算时间
            attr_values = {
                lat_h: struct.pack(">d", lat),
                lon_h: struct.pack(">d", 114.0),
                alt_h: struct.pack(">d", 100.0)
            }
            rti.updateAttributeValues(obj_instance, attr_values, b"")
            
            logging.info("[%s] 已推进到 %.1fs, 更新纬度至: %.4f", fed_name, current_time, lat)

    except Exception as e:
        logging.error("[%s] 运行错误: %s", fed_name, e)
    finally:
        try:
            rti.resignFederationExecution(rti1516e.DELETE_OBJECTS)
            logging.info("[%s] 已安全退出", fed_name)
        except:
            pass

if __name__ == "__main__":
    t1 = threading.Thread(target=federate_worker, args=("Federate_A", 30.0))
    t2 = threading.Thread(target=federate_worker, args=("Federate_B", 40.0))
    t3 = threading.Thread(target=federate_worker, args=("Federate_C", 50.0))
    t1.start()
    t2.start()
    t3.start()
    t1.join()
    t2.join()
    t3.join()
    logging.info("全联邦仿真结束")
