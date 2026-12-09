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
from collections import deque
from pydantic import BaseModel, ConfigDict
from typing import Deque, Dict, List, Tuple, Set, Any, Optional, Type

from hla import HLAFederate
from .interactions import (
    SetWaypoint,
    AddWaypoint,
    RadioSignal,
)
from .common import Team
from .schemas import (
    AddWaypointRequest,
    EmitSignalRequest,
    PauseRequest,
    PlayRequest,
    SetSpeedLimitRequest,
    SetWaypointRequest,
    SimulationConfig,
    TerminateRequest,
)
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


class SpeedMonitor:
    def __init__(self, window: float = 5.0, speed_limit: Optional[float] = None) -> None:
        self.window = window
        self.speed_limit = speed_limit
        self._speed = 0.0
        self._samples: Deque[Tuple[float, float]] = deque()
        self._interval_started_at = time.monotonic()
        self._paused_at: Optional[float] = None

    @property
    def speed(self) -> float:
        return self._speed

    def reset(self, sim_time: float) -> None:
        now = time.monotonic()
        self._speed = 0.0
        self._samples.clear()
        self._samples.append((sim_time, now))
        self._interval_started_at = now
        self._paused_at = None

    def sample(self, sim_time: float) -> None:
        if self._paused_at is not None:
            return
        now = time.monotonic()
        self._samples.append((sim_time, now))
        min_sim_time = sim_time - self.window
        while len(self._samples) > 1 and self._samples[1][0] <= min_sim_time:
            self._samples.popleft()
        sim_start, real_start = self._samples[0]
        sim_delta = sim_time - sim_start
        real_delta = now - real_start
        if sim_delta > 0 and real_delta > 0:
            self._speed = sim_delta / real_delta

    def get_limit_wait_time(
        self,
        current_time: float,
        target_time: float,
    ) -> float:
        if self.speed_limit is None:
            return 0.0
        sim_delta = target_time - current_time
        if sim_delta <= 0.0:
            return 0.0
        min_interval = sim_delta / self.speed_limit
        elapsed = time.monotonic() - self._interval_started_at
        return max(0.0, min_interval - elapsed)

    def wait_for_speed_limit(
        self,
        current_time: float,
        target_time: float,
        max_sleep: float | None = None,
    ) -> bool:
        wait_time = self.get_limit_wait_time(current_time, target_time)
        if wait_time <= 0.0:
            self.start_interval()
            return True
        if max_sleep is None or wait_time <= max_sleep:
            time.sleep(wait_time)
            self.start_interval()
            return True
        return False

    def start_interval(self) -> None:
        self._interval_started_at = time.monotonic()

    def pause(self) -> None:
        if self._paused_at is None:
            self._paused_at = time.monotonic()

    def resume(self, sim_time: float) -> None:
        if self._paused_at is None:
            if not self._samples:
                self.reset(sim_time)
            return

        now = time.monotonic()
        paused_duration = now - self._paused_at
        self._samples = deque(
            (sample_time, real_time + paused_duration)
            for sample_time, real_time in self._samples
        )
        self._interval_started_at += paused_duration
        self._paused_at = None
        if not self._samples:
            self.reset(sim_time)

    def set_speed_limit(self, speed_limit: Optional[float]) -> None:
        if speed_limit is not None and speed_limit <= 0:
            raise ValueError("speed_limit must be positive or None")
        self.speed_limit = speed_limit
        self.start_interval()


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
        self.stop_event = multiprocessing.Event()
    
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
        self.speed_monitor = SpeedMonitor(speed_limit=config.speed_limit)

    @property
    def alive_units(self) -> List[UnitData]:
        return [unit for unit in self.unit_datas.values() if unit.alive]

    @property
    def speed(self) -> float:
        return self.speed_monitor.speed

    def timeAdvanceGrant(self, time: float) -> None:
        super().timeAdvanceGrant(time)
        if not self.paused:
            self.speed_monitor.sample(self.time)

    def play(self, request: PlayRequest) -> None:
        if self.paused:
            self.paused = False
            self.speed_monitor.resume(self.time)
            logging.info("仿真环境开始运行")

    def pause(self, request: PauseRequest) -> None:
        if not self.paused:
            self.paused = True
            self.speed_monitor.pause()
            logging.info("仿真环境暂停运行")

    def set_speed_limit(self, request: SetSpeedLimitRequest) -> None:
        self.speed_monitor.set_speed_limit(request.speed_limit)

    def terminate(self, request: TerminateRequest) -> None:
        if not self.terminated:
            self.terminated = True
            self.stop_event.set()

    def set_waypoint(self, request: SetWaypointRequest) -> None:
        interaction = SetWaypoint(
            uids=request.uids,
            waypoint=request.waypoint
        )
        self.send(interaction)

    def add_waypoint(self, request: AddWaypointRequest) -> None:
        interaction = AddWaypoint(
            uids=request.uids,
            waypoint=request.waypoint
        )
        self.send(interaction)

    def emit_signal(self, request: EmitSignalRequest) -> None:
        signal = RadioSignal.model_construct_fast(
            duration=request.duration,
            from_uid=request.from_uid,
            from_txid=request.from_txid,
            freq_band=request.freq_band,
            modulation_type=request.modulation_type,
            payload=request.payload.to_bytes(),
        )
        start_time = self.time if request.start_time is None else request.start_time
        self.send(signal, target_time=start_time)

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

        self.register_interaction(SetWaypoint, publish=True, subscribe=False)
        self.register_interaction(AddWaypoint, publish=True, subscribe=False)
        self.register_interaction(RadioSignal, publish=True, subscribe=False)

    def _start_federates(
        self,
        federate_cls: Type[HLAFederate],
        count: int,
    ) -> None:
        for fid in range(count):
            federate_name = f"{self.config.federation_name}_{federate_cls.__name__}_{fid}"
            process = federate_cls.run(
                fid=fid,
                config=self.config,
                barrier=self.barrier,
                stop_event=self.stop_event,
            )
            process.start()
            self.federates[federate_name] = HLAFederateInstance(
                name=federate_name,
                process=process
            )
            logging.info("启动 %s 成功", federate_name)

    def shutdown_federates(self, timeout: float = 2.0) -> None:
        self.stop_event.set()
        for federate in self.federates.values():
            federate.process.join(timeout=timeout)
            if federate.process.is_alive():
                logging.warning("强制终止 %s", federate.name)
                federate.process.terminate()
                federate.process.join(timeout=0.2)
        self.cleanup()

    def cleanup(self) -> None:
        try:
            from .geos.tiles import AsterGDEMTile
            AsterGDEMTile.unlink_owned()
        except Exception:
            logging.exception("清理共享内存失败")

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

        self._start_federates(MobilityFederate, self.config.n_mobility_federate)
        self._start_federates(UnitFederate, self.config.n_unit_federate)
        self._start_federates(TransmitFederate, self.config.n_transmit_federate)
        self._start_federates(TopologyFederate, self.config.n_topology_federate)
        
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
        self.speed_monitor.reset(self.time)
        if self.paused:
            self.speed_monitor.pause()
        self.register_sync_point("InitComplete")
        
        logging.info("初始化完成")

    def resign(self):
        super().resign()

    def _run(self) -> None:
        try:
            self.initialize()
            self.wait_sync_point("InitComplete")
            self.play(PlayRequest())
            while (not self.terminated and self.time < self.config.max_run_time
                   and any(f.process.is_alive() for f in self.federates.values())):
                self.evoke_all_callbacks()
                target_time = min(self.time + self.config.update_interval, self.config.max_run_time)
                self.speed_monitor.wait_for_speed_limit(self.time, target_time)
                self.time_advance(target_time)
            logging.info("仿真停止于 %.6f s（目标 %.6f s）", self.time, self.config.max_run_time)
        finally:
            self.shutdown_federates()
