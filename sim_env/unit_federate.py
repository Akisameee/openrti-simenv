from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    MessageRetractionHandle,

)
import logging
import time
import random
import time
import threading
import multiprocessing
from multiprocessing.synchronize import Event as MPEvent
from typing import TYPE_CHECKING, Dict, List, Set, Tuple, Optional, Union
if TYPE_CHECKING:
    from .configs import SimulationConfig

from hla import HLAFederate
from .units import UnitData, UnitDataHandler, BaseUnit
from .radios import (
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .interactions import (
    TerminationEvent,
    SetWaypointRequest,
    AddWaypointRequest,
    ArrivedTarget,
    RadioEmission,
    ReceiveTransmitRequest
)
from .geos import AsterGDEMQuerier

logging.basicConfig(
    level=logging.INFO,
    format='[%(processName)s] %(message)s',
    datefmt='%H:%M:%S'
)

class UnitFederate(HLAFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
        *args,
        **kwargs
    ) -> None:
        self.config = config
        self.fid = fid
        super().__init__(
            name = f"{config.federation_name}_UnitFederate_{fid}",
            rtinode_address = config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler(
            after_add=self.after_unit_add,
            after_remove=self.after_unit_remove
        )
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler(
            after_add=self.after_transmitter_add,
            freq_ranges=config.freq_ranges,
        )
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler(
            after_add=self.after_receiver_add,
            freq_ranges=config.freq_ranges,
        )
        self.units: Dict[int, BaseUnit] = {}
        
        self.barrier = barrier
        self.terminated: bool = False
        self.stop_event = stop_event

    def manages(self, data: Union[int, UnitData]) -> bool:
        if isinstance(data, int): return data % self.config.n_unit_federate == self.fid
        else: return data.uid % self.config.n_unit_federate == self.fid

    def after_unit_add(self, unit_data: UnitData) -> None:
        if self.manages(unit_data):
            # 从 MonitorFederate 接管实例属性的所有权
            self.aquire_attr_ownership(
                unit_data,
                set(UnitData.__hla_attr_metas__.keys()) - {"pose"},
                "request"
            )
            unit = BaseUnit.from_data(self, unit_data)
            self.units[unit.data.uid] = unit
    
    def after_unit_remove(self, unit_data: UnitData) -> None:
        if self.manages(unit_data):
            self.units.pop(unit_data.uid, None)

    def after_transmitter_add(self, transmitter: RadioTransmitter) -> None:
        if self.manages(transmitter.host_uid):
            self.aquire_attr_ownership(
                transmitter,
                {"freq_band", "attitude"},
                "request"
            )

    def after_receiver_add(self, receiver: RadioReceiver) -> None:
        if self.manages(receiver.host_uid):
            self.aquire_attr_ownership(
                receiver,
                {"freq_band", "attitude"},
                "request"
            )
    
    def add_unit(self, unit_data: UnitData) -> None:
        self.register_instance(unit_data)
        logging.debug("注册实例: %s (%s)", unit_data.name, unit_data._instance_handle)
        unit_data.sync_attrs(self.ambassador, "*")
        self.unit_datas[unit_data._instance_handle] = unit_data

        unit = BaseUnit.from_data(self, unit_data)
        self.units[unit.data.uid] = unit

    def _rti_register(self) -> None:
        self.register_class(UnitData, "*", "*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(RadioTransmitter, "*", "*")
        self.bind_discover_instance(RadioTransmitter, self.radio_transmitters.on_discover)
        self.bind_remove_instance(RadioTransmitter, self.radio_transmitters.on_remove)
        self.bind_reflect_attributes(RadioTransmitter, self.radio_transmitters.on_reflect)
        self.register_class(RadioReceiver, "*", "*")
        self.bind_discover_instance(RadioReceiver, self.radio_receivers.on_discover)
        self.bind_remove_instance(RadioReceiver, self.radio_receivers.on_remove)
        self.bind_reflect_attributes(RadioReceiver, self.radio_receivers.on_reflect)
        
        self.register_interaction(TerminationEvent, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent, TerminationEvent.on_receive)
        self.register_interaction(SetWaypointRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(SetWaypointRequest, SetWaypointRequest.on_receive)
        self.register_interaction(AddWaypointRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(AddWaypointRequest, AddWaypointRequest.on_receive)
        self.register_interaction(ArrivedTarget, publish=False, subscribe=True)
        self.bind_receive_interaction(ArrivedTarget, ArrivedTarget.on_receive)

        self.register_interaction(RadioEmission, publish=True, subscribe=False)
        self.register_interaction(ReceiveTransmitRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(ReceiveTransmitRequest, ReceiveTransmitRequest.on_receive)

    def initialize(self):
        self.connect()
        logging.info("已连接")
        self.handle = self.join_federation(self.config.federation_name)
        logging.info("已加入联邦: %s", self.config.federation_name)

        self._rti_register()
        if self.barrier:
            self.barrier.wait()
        
        self.wait_sync_point("InitSync")
        self.evoke_all_callbacks()

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info("初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        timestep = 0
        while not self.terminated and not self.should_stop:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval
            # target_time = self.time + self.config.lookahead
            if target_time > self.config.max_run_time:
                break
            
            if int(self.time / self.config.update_interval) > timestep:
                timestep = int(self.time / self.config.update_interval)
                for unit in self.units.values():
                    unit.update()
            self.next_message_advance(target_time)
            if self.should_stop:
                break
            logging.debug("已推进到 %.4fs", self.time)

    @classmethod
    def run(
        cls,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        stop_event: Optional[MPEvent] = None,
    ) -> multiprocessing.Process:
        return super().run(
            fid = fid,
            config = config,
            barrier = barrier,
            stop_event = stop_event,
            name = f"{config.federation_name}_UnitFederate_{fid}"
        )
