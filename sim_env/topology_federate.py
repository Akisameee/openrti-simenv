import logging
import multiprocessing
import threading
from itertools import combinations
from typing import TYPE_CHECKING, Dict, Iterable, Optional, Tuple

from hla import HLAFederate

from .base import Team
from .geos import AsterGDEMQuerier
from .links import LinkData
from .radios import RadioManager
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

        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.managed_teams = tuple(
            team for index, team in enumerate(Team)
            if index % config.n_topology_federate == fid
        )
        self.managed_links: Dict[Team, Dict[Tuple[int, int], LinkData]] = {
            team: {} for team in self.managed_teams
        }

        self.barrier = barrier
        self.terminated = False
        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)

    def get_networking_freq(self, team: Team) -> int:
        return int(self.config.team_configs[team].networking_freq)

    def is_link_compatible(self, unit_data_from: UnitData, unit_data_to: UnitData) -> bool:
        return unit_data_from.alive and \
            unit_data_to.alive and \
            unit_data_from.team == unit_data_to.team and \
            unit_data_from.protocol_type.support(unit_data_to.protocol_type)

    def build_available_edges(self, unit_datas: Iterable[UnitData]) -> Dict[Tuple[int, int], float]:
        available_edges: Dict[Tuple[int, int], float] = {}
        team_units = sorted(
            [unit_data for unit_data in unit_datas if unit_data is not None and unit_data.alive],
            key=lambda unit_data: unit_data.uid,
        )

        for unit_data_from, unit_data_to in combinations(team_units, 2):
            if not self.is_link_compatible(unit_data_from, unit_data_to):
                continue
            distance = unit_data_from.pose.distance(unit_data_to.pose)
            if distance >= self.config.max_comm_range:
                continue
            available_edges[(unit_data_from.uid, unit_data_to.uid)] = distance
        return available_edges

    def add_link(self, team: Team, link_data: LinkData) -> None:
        self.register_instance(link_data)
        logging.debug("注册拓扑链路实例: %s", link_data.name)
        link_data.sync_attrs(self.ambassador, "*")
        self.managed_links[team][(link_data.from_uid, link_data.to_uid)] = link_data

    def update_link(self, link_data: LinkData) -> None:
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

    def _sync_team_links(self, team: Team) -> None:
        team_links = self.managed_links[team]
        team_units = self.unit_datas.get_units(team=team, alive=True)
        available_edges = self.build_available_edges(team_units)
        networking_freq = self.get_networking_freq(team)

        deleted = False
        for edge in sorted(team_links.keys() - available_edges.keys()):
            link_data = team_links.pop(edge)
            self.delete_instance(link_data)
            deleted = True

        if deleted:
            self.evoke_all_callbacks()

        for edge in sorted(available_edges.keys() - team_links.keys()):
            from_uid, to_uid = edge
            from_unit = self.unit_datas.uid_map[from_uid]
            to_unit = self.unit_datas.uid_map[to_uid]
            if from_unit is None or to_unit is None:
                continue
            self.add_link(
                team,
                LinkData.model_construct_fast(
                    name=f"{from_unit.name}-{to_unit.name}-omni",
                    from_uid=from_uid,
                    to_uid=to_uid,
                    protocol_type=from_unit.protocol_type,
                    distance=available_edges[edge],
                    active=True,
                    freq=networking_freq,
                    path_loss=self.radio_manager.get_path_loss(
                        from_unit.pose,
                        to_unit.pose,
                        networking_freq,
                    ),
                )
            )

        for edge, link_data in team_links.items():
            from_unit = self.unit_datas.uid_map[link_data.from_uid]
            to_unit = self.unit_datas.uid_map[link_data.to_uid]
            if from_unit is None or to_unit is None:
                continue
            link_data.distance = available_edges[edge]
            link_data.active = True
            link_data.path_loss = self.radio_manager.get_path_loss(
                from_unit.pose,
                to_unit.pose,
                link_data.freq,
            )
            link_data.sync_attrs(self.ambassador, {"distance", "active", "path_loss"})

    def _sync_link_topology(self) -> None:
        for team in self.managed_teams:
            self._sync_team_links(team)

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
        self._sync_link_topology()

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info("初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        self.evoke_all_callbacks()
        self._sync_link_topology()

        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.topology_update_interval
            if target_time > self.config.max_run_time:
                break

            self.time_advance(target_time, wait=False)
            while not self.time_granted:
                for team_links in self.managed_links.values():
                    for link_data in list(team_links.values()):
                        self.update_link(link_data)
                        self.evoke_all_callbacks()
                        if self.time_granted:
                            break
                    if self.time_granted:
                        break
                self.evoke_all_callbacks()
            self._sync_link_topology()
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
