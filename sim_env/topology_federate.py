import logging
import multiprocessing
import threading
from typing import TYPE_CHECKING, Dict, Optional, Tuple

from hla import HLAFederate

from .base import Team
from .interactions import TerminationEvent
from .links import LinkData
from .topology import TopologyManager
from .units import UnitDataHandler, UnitData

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
        self.topology_manager = TopologyManager(config.max_comm_range)
        self._edge_lids: Dict[Tuple[int, int], int] = self.topology_manager.build_edge_lids(config.unit_datas)

        n_topology_federate = max(1, min(config.n_topology_federate, len(Team)))
        self.managed_teams = tuple(
            team for index, team in enumerate(Team)
            if index % n_topology_federate == fid
        )
        self.managed_links: Dict[Team, Dict[Tuple[int, int], LinkData]] = {
            team: {} for team in self.managed_teams
        }

        self.barrier = barrier
        self.terminated = False

    def add_link(self, team: Team, link_data: LinkData) -> None:
        self.register_instance(link_data)
        logging.debug("注册拓扑链路实例: %s (%s)", link_data.name, link_data._instance_handle)
        link_data.sync_attrs(self.ambassador, "*")
        self.divest_attr_ownership(link_data, {"path_loss", "sinr"}, "if-wanted")
        self.managed_links[team][(link_data.from_uid, link_data.to_uid)] = link_data

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(LinkData, publish="*", subscribe=None)

        self.register_interaction(TerminationEvent, publish=False, subscribe=True)
        self.bind_receive_interaction(TerminationEvent, TerminationEvent.on_receive)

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

    def _sync_link_topology(self) -> None:
        self.topology_manager.update(self.unit_datas.values(), self.managed_teams)

        for team in self.managed_teams:
            available_edges = set(self.topology_manager.available_graphs[team].edges())
            active_edges = set(self.topology_manager.topology_graphs[team].edges())
            team_links = self.managed_links[team]

            deleted = False
            for edge in sorted(team_links.keys() - available_edges):
                deleted = True
                link_data = team_links.pop(edge, None)
                if link_data is not None:
                    self.delete_instance(link_data)

            if deleted:
                self.evoke_all_callbacks()

            for edge in sorted(available_edges - team_links.keys()):
                from_uid, to_uid = edge
                from_unit = self.unit_datas.uid_map[from_uid]
                to_unit = self.unit_datas.uid_map[to_uid]
                link_data = LinkData.model_construct_fast(
                    lid=self._edge_lids[edge],
                    name=f"{from_unit.name}-{to_unit.name}",
                    from_uid=from_uid,
                    to_uid=to_uid,
                    protocol_type=from_unit.protocol_type,
                    distance=from_unit.pose.distance(to_unit.pose),
                    active=edge in active_edges,
                    freq=int(3e7),
                )
                self.add_link(team, link_data)

            for edge, link_data in team_links.items():
                from_unit = self.unit_datas.uid_map[link_data.from_uid]
                to_unit = self.unit_datas.uid_map[link_data.to_uid]
                link_data.distance = from_unit.pose.distance(to_unit.pose)
                link_data.active = edge in active_edges
                link_data.sync_attrs(self.ambassador, {"distance", "active"})

            logging.info(
                "[Topology %s] nodes=%d available_edges=%d active_edges=%d",
                team.name,
                self.topology_manager.available_graphs[team].number_of_nodes(),
                self.topology_manager.available_graphs[team].number_of_edges(),
                self.topology_manager.topology_graphs[team].number_of_edges(),
            )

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

            self.time_advance(target_time)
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
            name=f"{config.federation_name}_TopologyFederate_{fid}"
        )
