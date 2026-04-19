from rti1516e import (
    AttributeHandle
)
import logging
import multiprocessing
import threading
from itertools import combinations
from typing import TYPE_CHECKING, Any, Dict, Set, Union, Optional, Tuple

from hla import HLAFederate
from sim_env.radios.antenna import AntennaType

from .base import Team
from .geos import AsterGDEMQuerier
from .links import LinkData, LinkDataHandler
from .radios import RadioManager, Antenna
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .configs import SimulationConfig


class TopologyFederate(HLAFederate):
    def __init__(
        self,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
        *args,
        **kwargs
    ) -> None:
        self.fid = fid
        self.config = config
        super().__init__(
            name=f"{config.federation_name}_TopologyFederate_{fid}",
            rtinode_address=config.rtinode_address,
        )

        self.unit_datas: UnitDataHandler = UnitDataHandler(
            after_reflect=self.after_unit_reflect
        )
        self.link_datas: LinkDataHandler = LinkDataHandler()
        # 记录正在建立的链路，键为 (频率, (from_uid, to_uid))，值为等待建立链路的节点（对方）ID
        self.building_links: Dict[Tuple[int, Tuple[int, int]], int] = {}

        self.barrier = barrier
        self.terminated: bool = False
        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)

    def manages(self, data: Union[int, UnitData, LinkData]) -> bool:
        if isinstance(data, int): uid = data
        elif isinstance(data, UnitData): uid = data.uid
        elif isinstance(data, LinkData): uid = data.from_uid
        else: return False
        return uid % self.config.n_topology_federate == self.fid
    
    def build_link_data(self, from_uid: int, to_uid: int, freq: int) -> Optional[LinkData]:
        from_unit = self.unit_datas.uid_map.get(from_uid)
        to_unit = self.unit_datas.uid_map.get(to_uid)
        if from_unit is None or to_unit is None:
            return None
        return LinkData.model_construct_fast(
            name=f"{from_unit.name}<->{to_unit.name}",
            from_uid=from_uid,
            to_uid=to_uid,
            protocol_type=from_unit.protocol_type,
            distance=from_unit.pose.distance(to_unit.pose),
            active=True,
            freq=freq,
            path_loss=self.radio_manager.get_path_loss(
                from_unit.pose,
                to_unit.pose,
                freq,
            ),
        )

    def add_link(self, link_data: LinkData) -> None:
        self.register_instance(link_data)
        logging.debug("注册链路实例: %s", link_data.name)
        link_data.sync_attrs(self.ambassador, "*")
        self.link_datas[link_data._instance_handle] = link_data

    def remove_link(self, link_data: LinkData) -> None:
        self.delete_instance(link_data)
        logging.debug("删除链路实例: %s", link_data.name)
        del self.link_datas[link_data._instance_handle]

    def update_link(self, link_data: LinkData) -> None:
        if not self.link_datas.get(link_data._instance_handle):
            return
        from_unit = self.unit_datas.uid_map[link_data.from_uid]
        to_unit = self.unit_datas.uid_map[link_data.to_uid]
        if from_unit is None or to_unit is None:
            return
        link_data.distance = from_unit.pose.distance(to_unit.pose)
        link_data.path_loss = self.radio_manager.get_path_loss(
            from_unit.pose,
            to_unit.pose,
            link_data.freq,
        )
        link_data.sync_attrs(self.ambassador, {"distance", "path_loss"})

    # --- 组网链路更新 ---
    def build_available_edges(self, team: Team) -> Dict[Tuple[int, int], float]:
        available_edges: Dict[Tuple[int, int], float] = {}
        unit_datas = sorted(self.unit_datas.get_units(team=team, alive=True), key=lambda x: x.uid)
        for unit_data_from, unit_data_to in combinations(unit_datas, 2):
            if not self.manages(unit_data_from):
                continue
            if not unit_data_from.protocol_type.support(unit_data_to.protocol_type):
                continue
            distance = unit_data_from.pose.distance(unit_data_to.pose)
            if distance >= self.config.max_comm_range:
                continue
            available_edges[(unit_data_from.uid, unit_data_to.uid)] = distance
        return available_edges

    def update_networking_links(self) -> None:
        for team in Team:
            available_edges = self.build_available_edges(team)
            networking_freq = self.config.team_configs[team].networking_freq

            network_links = self.link_datas.freq_map.get(networking_freq, {})
            for edge, link_data in list(network_links.items()):
                from_unit = self.unit_datas.get(link_data.from_uid)
                if not from_unit: continue
                if from_unit.team != team: continue
                if edge not in available_edges:
                    self.remove_link(link_data)
                else:
                    del available_edges[edge]

            for edge, distance in available_edges.items():
                from_uid, to_uid = edge
                link_data = self.build_link_data(from_uid, to_uid, networking_freq)
                self.add_link(link_data)

    # --- 传输链路更新 ---
    def check_antenna(self, unit_uid: int, antenna: Antenna) -> Optional[Tuple[int, Tuple[int, int]]]:
        if antenna.freq == 0 or antenna.target_uid == -1:
            return None
        from_uid, to_uid = sorted((unit_uid, antenna.target_uid))
        return (antenna.freq, (from_uid, to_uid))

    def _activate_link(self, unit_uid: int, antenna: Antenna) -> None:
        key = self.check_antenna(unit_uid, antenna)
        if key is None: return

        freq, (from_uid, to_uid) = key
        if not self.manages(from_uid): return

        # 已经有链路了，说明状态已同步，直接跳过
        link_data = self.link_datas.get((freq, (from_uid, to_uid)))
        if link_data is not None:
            logging.warning(
                "检测到潜在的传输链路建立: %d -> %d @ %d Hz, 但已存在链路实例",
                unit_uid, antenna.target_uid, freq
            )
            return

        pending_uid = self.building_links.get(key)
        if pending_uid is None:
            # 第一个端点上线，等待对端
            self.building_links[key] = antenna.target_uid
            return

        if pending_uid == unit_uid:
            # 对端已经先记录过，这次刚好凑齐
            self.building_links.pop(key, None)
            link_data = self.build_link_data(from_uid, to_uid, freq)
            self.add_link(link_data)
            return

        if pending_uid == antenna.target_uid:
            # 同一端重复上报“我要连过去”，忽略
            return

        logging.warning(
            "链路建立状态冲突: %d -> %d @ %d Hz, pending_uid=%s",
            unit_uid, antenna.target_uid, freq, pending_uid
        )
        self.building_links[key] = antenna.target_uid

    def _deactivate_link(self, unit_uid: int, antenna: Antenna) -> None:
        key = self.check_antenna(unit_uid, antenna)
        if key is None: return

        freq, (from_uid, to_uid) = key
        if not self.manages(from_uid): return

        link_data = self.link_datas.get(key)
        if link_data is not None:
            # 真正存在链路，先删链，再记录“这一侧已下线”
            self.remove_link(link_data)
            self.building_links[key] = unit_uid
            return

        pending_uid = self.building_links.get(key)
        if pending_uid is None:
            logging.warning(
                "检测到潜在的传输链路断开: %d <-> %d @ %d Hz, 但未检测到记录的待建状态",
                unit_uid, antenna.target_uid, freq
            )
            return

        if pending_uid == antenna.target_uid:
            # 另一侧已先下线，或之前是未完成建立的待建状态，现在可以清掉
            self.building_links.pop(key, None)
            return

        if pending_uid == unit_uid:
            # 同一侧重复下线
            logging.warning(
                "检测到潜在的传输链路断开: %d <-> %d @ %d Hz, 但已记录为该侧下线",
                unit_uid, antenna.target_uid, freq
            )
            return

        logging.warning(
            "链路删除状态冲突: %d <-> %d @ %d MHz, pending_uid=%s",
            unit_uid, antenna.target_uid, freq, pending_uid
        )
        
    def update_transceiver_links(self, unit_data: UnitData) -> None:
        for antenna_old, antenna_new in unit_data.antennas._update_target.copy():
            self._deactivate_link(unit_data.uid, antenna_old)
            self._activate_link(unit_data.uid, antenna_new)

    def after_unit_reflect(self, unit_data: UnitData, attr_values: Dict[AttributeHandle, bytes]) -> None:
        if any(
            attr_name in {"antennas"}
            for attr_handle in attr_values
            for attr_name in [UnitData._handles_to_attrs.get(attr_handle)]
        ):
            self.update_transceiver_links(unit_data)

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(LinkData, publish="*", subscribe=None)
        # self.bind_discover_instance(LinkData, self.link_datas.on_discover)
        # self.bind_remove_instance(LinkData, self.link_datas.on_remove)
        # self.bind_reflect_attributes(LinkData, self.link_datas.on_reflect)

    def initialize(self) -> None:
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

        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.topology_update_interval
            if target_time > self.config.max_run_time:
                break
            
            self.update_networking_links()
            self.time_advance(target_time, wait=False)
            while not self.time_granted:
                for link_data in list(self.link_datas.values()):
                    self.update_link(link_data)
                    self.evoke_all_callbacks()
                    if self.time_granted:
                        break
                self.evoke_all_callbacks()
            logging.debug("已推进到 %.4fs", self.time)

    @classmethod
    def run(
        cls,
        fid: int,
        config: "SimulationConfig",
        barrier: Optional[threading.Barrier] = None,
    ) -> multiprocessing.Process:
        return super().run(
            fid=fid,
            config=config,
            barrier=barrier,
            name=f"{config.federation_name}_TopologyFederate_{fid}",
        )
