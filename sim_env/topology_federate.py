from rti1516e import (
    AttributeHandle,
)
import logging
import multiprocessing
import threading
from itertools import combinations
from functools import cached_property
from typing import TYPE_CHECKING, Any, Dict, Set, Union, Optional, Tuple

from hla import HLAFederate

from .base import Team
from .geos import AsterGDEMQuerier
from .links import LinkData, LinkDataHandler, LinkType
from .radios import RadioManager, Antenna, AntennaType, FrequencyBand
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
        # 记录正在建立的链路，键为 (uid, antenna_idx, peer_uid)，值为该端天线状态
        self.building_links: Dict[Tuple[int, int, int], Antenna] = {}

        self.barrier = barrier
        self.terminated: bool = False
        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)

    @cached_property
    def _antenna_handle(self):
        return UnitData._attrs_to_handles["antennas"]
    
    def manages(self, data: Union[int, UnitData, LinkData]) -> bool:
        if isinstance(data, int): uid = data
        elif isinstance(data, UnitData): uid = data.uid
        elif isinstance(data, LinkData): uid = data.from_uid
        else: return False
        return uid % self.config.n_topology_federate == self.fid
    
    def build_link_data(
        self,
        from_uid: int,
        to_uid: int,
        from_antenna_idx: int,
        to_antenna_idx: int,
        freq_band: FrequencyBand,
        type: LinkType
    ) -> Optional[LinkData]:
        from_unit = self.unit_datas.uid_map.get(from_uid)
        to_unit = self.unit_datas.uid_map.get(to_uid)
        if from_unit is None or to_unit is None:
            return None
        return LinkData.model_construct_fast(
            name=f"{from_unit.name}<->{to_unit.name}",
            from_uid=from_uid,
            to_uid=to_uid,
            from_antenna_idx=from_antenna_idx,
            to_antenna_idx=to_antenna_idx,
            type=type,
            protocol_type=from_unit.protocol_type,
            distance=from_unit.pose.distance(to_unit.pose),
            active=True,
            freq_band=freq_band,
            path_loss=self.radio_manager.get_path_loss(
                from_unit.pose,
                to_unit.pose,
                freq_band.midpoint,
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
        from_unit = self.unit_datas[link_data.from_uid]
        to_unit = self.unit_datas.uid_map[link_data.to_uid]
        if from_unit is None or to_unit is None:
            return
        link_data.distance = from_unit.pose.distance(to_unit.pose)
        link_data.path_loss = self.radio_manager.get_path_loss(
            from_unit.pose,
            to_unit.pose,
            link_data.freq_band.midpoint,
        )
        link_data.sync_attrs(self.ambassador, {"distance", "path_loss"})

    def get_networking_freq_band(self, team: Team) -> FrequencyBand:
        return self.config.team_configs[team].networking_freq_band

    @staticmethod
    def get_omni_antenna(unit_data: UnitData) -> Optional[Antenna]:
        return next(
            (antenna for antenna in unit_data.antennas if antenna.type == AntennaType.OMNI),
            None
        )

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
            networking_freq_band = self.get_networking_freq_band(team)

            network_links = [
                link_data for link_data in self.link_datas.values()
                if link_data is not None and link_data.type == LinkType.NETWORKING
            ]
            for link_data in network_links:
                from_unit = self.unit_datas.get(link_data.from_uid)
                if not from_unit: continue
                if from_unit.team != team: continue
                edge = link_data.edge
                if edge not in available_edges:
                    self.remove_link(link_data)
                else:
                    del available_edges[edge]

            for edge, distance in available_edges.items():
                from_uid, to_uid = edge
                from_unit = self.unit_datas.uid_map.get(from_uid)
                to_unit = self.unit_datas.uid_map.get(to_uid)
                if from_unit is None or to_unit is None:
                    continue
                from_antenna = self.get_omni_antenna(from_unit)
                to_antenna = self.get_omni_antenna(to_unit)
                if from_antenna is None or to_antenna is None:
                    logging.warning("组网链路 %s 缺少 OMNI 天线", edge)
                    continue
                link_data = self.build_link_data(
                    from_uid,
                    to_uid,
                    from_antenna.idx,
                    to_antenna.idx,
                    networking_freq_band,
                    LinkType.NETWORKING
                )
                if link_data is not None:
                    self.add_link(link_data)

    # --- 传输链路更新 ---
    def check_antenna(self, unit_uid: int, antenna: Antenna) -> Optional[Tuple[int, int, int]]:
        if antenna.idx < 0 or not antenna.working or antenna.target_uid == -1:
            return None
        return (unit_uid, antenna.idx, antenna.target_uid)

    def _find_pending_peer(
        self,
        unit_uid: int,
        antenna: Antenna
    ) -> Tuple[Optional[Tuple[int, int, int]], Optional[Antenna]]:
        for pending_key, pending_antenna in self.building_links.items():
            pending_uid, _, pending_peer_uid = pending_key
            if pending_uid != antenna.target_uid:
                continue
            if pending_peer_uid != unit_uid:
                continue
            if pending_antenna.freq_band != antenna.freq_band:
                continue
            return pending_key, pending_antenna
        return None, None

    def _build_transmit_link_data(
        self,
        unit_uid: int,
        antenna: Antenna,
        peer_uid: int,
        peer_antenna: Antenna
    ) -> Optional[LinkData]:
        from_uid, to_uid = sorted((unit_uid, peer_uid))
        if from_uid == unit_uid:
            from_antenna_idx = antenna.idx
            to_antenna_idx = peer_antenna.idx
        else:
            from_antenna_idx = peer_antenna.idx
            to_antenna_idx = antenna.idx
        return self.build_link_data(
            from_uid,
            to_uid,
            from_antenna_idx,
            to_antenna_idx,
            antenna.freq_band,
            LinkType.TRANSMIT
        )

    def _find_reflected_antenna(
        self,
        unit_uid: int,
        target_uid: int,
        freq_band: FrequencyBand
    ) -> Optional[Antenna]:
        unit_data = self.unit_datas.uid_map.get(unit_uid)
        if unit_data is None:
            return None
        return next(
            (
                antenna for antenna in unit_data.antennas
                if antenna.target_uid == target_uid and antenna.freq_band == freq_band
            ),
            None
        )

    def _activate_link(self, unit_uid: int, antenna: Antenna) -> None:
        key = self.check_antenna(unit_uid, antenna)
        if key is None: return

        from_uid, to_uid = sorted((unit_uid, antenna.target_uid))
        if not self.manages(from_uid): return

        link_data = self.link_datas.get_endpoint_peer(unit_uid, antenna.idx, antenna.target_uid)
        if link_data is not None:
            logging.warning(
                "检测到传输链路建立: %d:%d -> %d @ %s, 但已存在链路实例",
                unit_uid, antenna.idx, antenna.target_uid, antenna.freq_band
            )
            return
        
        pending_key, pending_antenna = self._find_pending_peer(unit_uid, antenna)
        # 第一个端点上线，等待对端
        if pending_key is None or pending_antenna is None:
            self.building_links[key] = antenna.model_copy()
            return
        # 第二个端点上线，创建链路
        self.building_links.pop(pending_key, None)
        link_data = self._build_transmit_link_data(
            unit_uid,
            antenna,
            pending_key[0],
            pending_antenna
        )
        if link_data is not None:
            self.add_link(link_data)

    def _deactivate_link(self, unit_uid: int, antenna: Antenna) -> None:
        key = self.check_antenna(unit_uid, antenna)
        if key is None: return

        from_uid, to_uid = sorted((unit_uid, antenna.target_uid))
        if not self.manages(from_uid): return

        link_data = self.link_datas.get_endpoint_peer(unit_uid, antenna.idx, antenna.target_uid)
        # 第二个端点下线，删除链路
        if link_data is not None:
            self.remove_link(link_data)
            peer_antenna = self._find_reflected_antenna(
                antenna.target_uid,
                unit_uid,
                antenna.freq_band
            )
            if peer_antenna is not None:
                self.building_links[
                    (antenna.target_uid, peer_antenna.idx, unit_uid)
                ] = peer_antenna.model_copy()
            return
        
        pending_antenna = self.building_links.pop(key, None)
        if pending_antenna is None:
            logging.warning(
                "检测到传输链路断开: %d:%d <-> %d @ %s, 但未检测到记录的待建状态",
                unit_uid, antenna.idx, antenna.target_uid, antenna.freq_band
            )
        
    def update_transceiver_links(self, unit_data: UnitData) -> None:
        for antenna_old, antenna_new in unit_data.antenna_channel_updates:
            self._deactivate_link(unit_data.uid, antenna_old)
            self._activate_link(unit_data.uid, antenna_new)

    def after_unit_reflect(self, unit_data: UnitData, attr_values: Dict[AttributeHandle, bytes]) -> None:
        if self._antenna_handle in attr_values:
            self.update_transceiver_links(unit_data)

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(LinkData, publish="*", subscribe=None)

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
            n_link_updates, max_link_updates = 0, len(self.link_datas)
            while not self.time_granted:
                if n_link_updates < max_link_updates:
                    link_data = self.link_datas.get_least_recent_updated()
                    if link_data is not None:
                        self.update_link(link_data)
                        n_link_updates += 1
                self.evoke_all_callbacks()
            logging.info(
                "已推进到 %.4fs, 更新 %d/%d 条链路",
                self.time, n_link_updates, len(self.link_datas)
            )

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
