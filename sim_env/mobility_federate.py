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
from typing import TYPE_CHECKING, Dict, List, Set, Tuple, Optional, Callable
if TYPE_CHECKING:
    from .configs import SimulationConfig

from hla import HLAFederate
from .units.base import UnitData
from .units.handler import UnitDataHandler
from .interactions import (
    ArrivedTarget,
)
from .mobility import MobilityManager
from .geos import AsterGDEMQuerier

logging.basicConfig(
    level=logging.INFO,
    format='[%(processName)s] %(message)s',
    datefmt='%H:%M:%S'
)

class MobilityFederate(HLAFederate):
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
            name = f"{config.federation_name}_MobilityFederate_{fid}",
            rtinode_address = config.rtinode_address,
        )
        self.querier = AsterGDEMQuerier()

        self.unit_datas: UnitDataHandler = UnitDataHandler(
            after_add=self.after_reflect_init,
            after_reflect=self.after_reflect,
        )

        self.mobility_manager: MobilityManager = MobilityManager(self.querier)
        
        self.barrier = barrier
        self.terminated: bool = False
        self.stop_event = stop_event

    def after_reflect_init(self, unit_data: UnitData) -> None:
        if unit_data.uid % self.config.n_mobility_federate == self.fid:
            # 从 MonitorFederate 接管 pose 的所有权
            self.aquire_attr_ownership(unit_data, "pose", "request")
            self.mobility_manager.add(unit_data)

    def after_reflect(
        self,
        unit_data: UnitData,
        attr_values: Dict[AttributeHandle, bytes]
    ) -> None:
        if unit_data.uid % self.config.n_mobility_federate == self.fid:
            if unit_data._attrs_to_handles["target"] in attr_values:
                self.mobility_manager.update_unit(unit_data)

    def _rti_register(self) -> None:
        self.register_class(UnitData, "pose", {"uid", "target", "pose", "state"})
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_interaction(ArrivedTarget, publish=True, subscribe=False)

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
        # 确保在初始化阶段就获取到所有实例的 pose 属性的所有权
        for unit_data in self.unit_datas.values():
            self.wait_for_ownership(unit_data, "pose")
        logging.info("初始化完成")

    def cleanup(self) -> None:
        from .geos.tiles import AsterGDEMTile
        AsterGDEMTile.unlink_owned()

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")
        
        while not self.terminated and not self.should_stop:
            self.evoke_all_callbacks()
            target_time = self.logical_time + self.config.update_interval
            if target_time > self.config.max_run_time:
                break
            
            self.mobility_manager.update(self.config.update_interval)
            for unit_data in self.unit_datas.values():
                if unit_data is not None:
                    unit_data.sync_attrs(self.ambassador, "pose")

            for idx, route in enumerate(self.mobility_manager.routes):
                arrived = route.update()
                if arrived: self.send(ArrivedTarget.model_construct_fast(
                    uid=self.mobility_manager.unit_datas[idx].uid
                ))
            
            self.time_advance(target_time)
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
            name = f"{config.federation_name}_MobilityFederate_{fid}"
        )
