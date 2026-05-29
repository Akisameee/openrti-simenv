from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

    FederationExecutionAlreadyExists
)
import logging
import time
import multiprocessing
from pydantic import BaseModel, ConfigDict
from typing import Dict, List, Tuple, Set, Any, Optional

from hla import HLAFederate
from .interactions import (
    SetWaypointRequest,
    AddWaypointRequest
)
from .base import Team
from .mobility import Pose
from .configs import SimulationConfig
from .units import UnitData, UnitType, UnitDataHandler
from .radios import (
    RadioPath,
    RadioPathHandler,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .unit_federate import UnitFederate
from .mobility_federate import MobilityFederate
from .transmit_federate import TransmitFederate
from .topology_federate import TopologyFederate

multiprocessing.set_start_method('spawn', force=True)


class HLAFederateInstance(BaseModel):
    name: str
    process: multiprocessing.Process
    handle: Optional[FederateHandle] = None
    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)


class MonitorFederate(HLAFederate):
    def __init__(
        self,
        config: SimulationConfig,
        fom_path: str = "./sim_env/simenv.xml"
    ) -> None:
        super().__init__(
            name=f"{config.federation_name}_MonitorFederate",
            rtinode_address=config.rtinode_address
        )
        self.config = config
        self.n_process = (
            config.n_mobility_federate +
            config.n_unit_federate +
            config.n_transmit_federate +
            config.n_topology_federate
        )
        self.barrier = multiprocessing.Barrier(self.n_process + 1)
        self.fom_path = fom_path
    
        self.federates: Dict[str, HLAFederateInstance] = {}
        self.unit_datas: UnitDataHandler = UnitDataHandler(config.unit_datas)
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler(
            config.radio_transmitters,
            freq_ranges=config.freq_ranges,
        )
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler(
            config.radio_receivers,
            freq_ranges=config.freq_ranges,
        )
        self.radio_paths: RadioPathHandler = RadioPathHandler(
            config.radio_paths,
            freq_ranges=config.freq_ranges,
        )

        self.paused: bool = True
        self.terminated: bool = False
        self.winner: Optional[Team] = None

    @property
    def alive_units(self) -> List[UnitData]:
        return [unit for unit in self.unit_datas.values() if unit.alive]
    
    def play(self) -> None:
        if self.paused:
            self.paused = False
            logging.info("仿真环境开始运行")

    def pause(self) -> None:
        if not self.paused:
            self.paused = True
            logging.info("仿真环境暂停运行")

    def terminate(self) -> None:
        if not self.terminated:
            self.terminated = True
            logging.info("仿真环境终止运行")

    def set_waypoint(self, uids: List[int], waypoint: Pose) -> None:
        interaction = SetWaypointRequest(
            uids=uids,
            waypoint=waypoint
        )
        self.send(interaction)

    def add_waypoint(self, uids: List[int], waypoint: Pose) -> None:
        interaction = AddWaypointRequest(
            uids=uids,
            waypoint=waypoint
        )
        self.send(interaction)

    def add_unit(self, data: UnitData) -> None:
        self.register_instance(data)
        logging.debug("注册节点实例: %s (%s)", data.name, data._instance_handle)
        data.sync_attrs(self.ambassador, "*")
        self.divest_attr_ownership(data, "*", "if-wanted")
        self.unit_datas[data._instance_handle] = data

    def add_radio_path(self, data: RadioPath) -> None:
        self.register_instance(data)
        logging.debug("注册链路实例: %s (%s)", data.name, data._instance_handle)
        data.sync_attrs(self.ambassador, "*")
        self.divest_attr_ownership(data, "*", "if-wanted")
        self.radio_paths[data._instance_handle] = data

    def add_transmitter(self, data: RadioTransmitter) -> None:
        self.register_instance(data)
        logging.debug("注册发射机实例: %s:%s (%s)", data.host_uid, data.id, data._instance_handle)
        data.sync_attrs(self.ambassador, "*")
        self.divest_attr_ownership(data, "*", "if-wanted")
        self.radio_transmitters[data._instance_handle] = data

    def add_receiver(self, data: RadioReceiver) -> None:
        self.register_instance(data)
        logging.debug("注册接收机实例: %s:%s (%s)", data.host_uid, data.id, data._instance_handle)
        data.sync_attrs(self.ambassador, "*")
        self.divest_attr_ownership(data, "*", "if-wanted")
        self.radio_receivers[data._instance_handle] = data

    def _rti_register(self) -> None:
        self.register_class(UnitData, "*", "*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)
        self.register_class(RadioPath, "*", "*")
        self.bind_discover_instance(RadioPath, self.radio_paths.on_discover)
        self.bind_remove_instance(RadioPath, self.radio_paths.on_remove)
        self.bind_reflect_attributes(RadioPath, self.radio_paths.on_reflect)
        self.register_class(RadioTransmitter, "*", "*")
        self.bind_discover_instance(RadioTransmitter, self.radio_transmitters.on_discover)
        self.bind_remove_instance(RadioTransmitter, self.radio_transmitters.on_remove)
        self.bind_reflect_attributes(RadioTransmitter, self.radio_transmitters.on_reflect)
        self.register_class(RadioReceiver, "*", "*")
        self.bind_discover_instance(RadioReceiver, self.radio_receivers.on_discover)
        self.bind_remove_instance(RadioReceiver, self.radio_receivers.on_remove)
        self.bind_reflect_attributes(RadioReceiver, self.radio_receivers.on_reflect)

        self.register_interaction(SetWaypointRequest, publish=True, subscribe=False)
        self.register_interaction(AddWaypointRequest, publish=True, subscribe=False)

    def initialize(self) -> None:
        self.connect()
        try:
            self.destroy_federation(self.config.federation_name)
            logging.info("注销联邦 %s 成功", self.config.federation_name)
        except Exception: pass
        try:
            self.create_federation(self.config.federation_name, self.fom_path)
            logging.info("创建联邦 %s 成功", self.config.federation_name)
        except FederationExecutionAlreadyExists: pass
        self.join_federation(self.config.federation_name)
        logging.info("加入联邦 %s 成功", self.config.federation_name)

        for mobility_fid in range(self.config.n_mobility_federate):
            federate_name = f"{self.config.federation_name}_MobilityFederate_{mobility_fid}"
            process = MobilityFederate.run(
                fid=mobility_fid,
                config=self.config,
                barrier=self.barrier
            )
            process.start()
            self.federates[federate_name] = HLAFederateInstance(
                name=federate_name,
                process=process
            )
            logging.info("启动移动性联邦 %s 成功", federate_name)

        for unit_fid in range(self.config.n_unit_federate):
            federate_name = f"{self.config.federation_name}_UnitFederate_{unit_fid}"
            process = UnitFederate.run(
                fid=unit_fid,
                config=self.config,
                barrier=self.barrier
            )
            process.start()
            self.federates[federate_name] = HLAFederateInstance(
                name=federate_name,
                process=process
            )
            logging.info("启动节点联邦 %s 成功", federate_name)
        for transmit_fid in range(self.config.n_transmit_federate):
            federate_name = f"{self.config.federation_name}_TransmitFederate_{transmit_fid}"
            process = TransmitFederate.run(
                fid=transmit_fid,
                config=self.config,
                barrier=self.barrier
            )
            process.start()
            self.federates[federate_name] = HLAFederateInstance(
                name=federate_name,
                process=process
            )
            logging.info("启动链路联邦 %s 成功", federate_name)
        for topology_fid in range(self.config.n_topology_federate):
            federate_name = f"{self.config.federation_name}_TopologyFederate_{topology_fid}"
            process = TopologyFederate.run(
                fid=topology_fid,
                config=self.config,
                barrier=self.barrier
            )
            process.start()
            self.federates[federate_name] = HLAFederateInstance(
                name=federate_name,
                process=process
            )
            logging.info("启动拓扑联邦 %s 成功", federate_name)
        
        self._rti_register()
        self.barrier.wait()
        
        self.register_sync_point("InitSync")

        for unit_data in self.config.unit_datas:
            self.add_unit(unit_data)
        for transmitter in self.config.radio_transmitters:
            self.add_transmitter(transmitter)
        for receiver in self.config.radio_receivers:
            self.add_receiver(receiver)
        # for radio_path in self.config.radio_paths:
        #     self.add_radio_path(radio_path)

        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        # 必须在初始数据同步后开启时间约束, 不能让初始数据同步也带上时间标签否则Monitor接收不到
        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()

        self.time_granted = True
        self.time = 0.0
        self.register_sync_point("InitComplete")
        
        logging.info("初始化完成")

    def resign(self):
        super().resign()

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        
        while any(f.process.is_alive() for f in self.federates.values()):
            self.evoke_all_callbacks()
            if self.paused:
                time.sleep(0.1)
                continue
            self.time_advance(self.time + self.config.update_interval)
