import logging
from itertools import combinations
from typing import Dict, Iterable, Iterator, Tuple

import networkx as nx
from networkx.utils import UnionFind

from ..base import Team
from ..radios import AntennaType
from ..units import UnitData


class TopologyManager:
    def __init__(self, max_comm_range: float) -> None:
        self.max_comm_range = max_comm_range
        self.available_graphs: Dict[Team, nx.Graph] = {
            team: nx.Graph(team=team.name) for team in Team
        }
        self.topology_graphs: Dict[Team, nx.Graph] = {
            team: nx.Graph(team=team.name) for team in Team
        }

    def get_transceiver_count(self, unit_data: UnitData) -> int:
        return sum(
            1 for antenna in unit_data.antennas
            if antenna.type == AntennaType.TRANSCEIVER
        )

    def is_link_compatible(
        self,
        unit_data_from: UnitData,
        unit_data_to: UnitData
    ) -> bool:
        return unit_data_from.alive and unit_data_to.alive and \
            unit_data_from.protocol_type.support(unit_data_to.protocol_type) and \
            unit_data_from.team == unit_data_to.team

    def iter_compatible_pairs(
        self,
        unit_datas: Iterable[UnitData]
    ) -> Iterator[Tuple[UnitData, UnitData]]:
        units = [unit_data for unit_data in unit_datas if unit_data is not None]
        for unit_data_from, unit_data_to in combinations(units, 2):
            if not self.is_link_compatible(unit_data_from, unit_data_to):
                continue
            yield unit_data_from, unit_data_to

    def build_edge_lids(self, unit_datas: Iterable[UnitData]) -> Dict[Tuple[int, int], int]:
        edge_lids: Dict[Tuple[int, int], int] = {}
        lid = 0
        sorted_units = sorted(
            (unit_data for unit_data in unit_datas if unit_data is not None),
            key=lambda unit_data: unit_data.uid
        )
        for unit_data_from, unit_data_to in self.iter_compatible_pairs(sorted_units):
            edge_lids[(unit_data_from.uid, unit_data_to.uid)] = lid
            lid += 1
        return edge_lids

    def check_link(
        self,
        unit_data_from: UnitData,
        unit_data_to: UnitData,
        distance: float | None = None
    ) -> bool:
        if not self.is_link_compatible(unit_data_from, unit_data_to):
            return False
        if distance is None: distance = unit_data_from.pose.distance(unit_data_to.pose)
        return distance < self.max_comm_range

    def build_available_graph(
        self,
        unit_datas: Iterable[UnitData],
        team: Team
    ) -> nx.Graph:
        graph = nx.Graph(team=team.name)
        team_units = sorted([
            unit_data for unit_data in unit_datas
            if unit_data is not None and unit_data.alive and unit_data.team == team
        ], key=lambda unit_data: unit_data.uid)

        for unit_data in team_units:
            graph.add_node(
                unit_data.uid,
                unit_data=unit_data,
                max_degree=self.get_transceiver_count(unit_data),
            )

        for unit_data_from, unit_data_to in self.iter_compatible_pairs(team_units):
            distance = unit_data_from.pose.distance(unit_data_to.pose)
            if not self.check_link(unit_data_from, unit_data_to, distance):
                continue
            graph.add_edge(
                unit_data_from.uid,
                unit_data_to.uid,
                weight=distance,
                distance=distance,
            )
        return graph

    def degree_constrained_kruskal(self, graph: nx.Graph) -> nx.Graph:
        mst = nx.Graph(team=graph.graph.get("team"))
        mst.add_nodes_from(graph.nodes(data=True))
        if graph.number_of_nodes() <= 1:
            return mst

        edges = sorted(
            graph.edges(data=True),
            key=lambda edge: (edge[2].get("weight", 1.0), edge[0], edge[1])
        )
        degree_limits = {
            node: data.get("max_degree", 0)
            for node, data in graph.nodes(data=True)
        }
        degree_count = {node: 0 for node in graph.nodes()}
        union_find = UnionFind(graph.nodes())

        for u, v, data in edges:
            if degree_count[u] >= degree_limits.get(u, 0):
                continue
            if degree_count[v] >= degree_limits.get(v, 0):
                continue
            if union_find[u] == union_find[v]:
                continue

            mst.add_edge(u, v, **data)
            degree_count[u] += 1
            degree_count[v] += 1
            union_find.union(u, v)

            if mst.number_of_edges() == graph.number_of_nodes() - 1:
                break

        return mst

    def update(
        self,
        unit_datas: Iterable[UnitData],
        teams: Iterable[Team] | None = None
    ) -> Dict[Team, nx.Graph]:
        unit_datas = list(unit_datas)
        teams = list(Team) if teams is None else list(teams)
        for team in teams:
            available_graph = self.build_available_graph(unit_datas, team)
            topology_graph = self.degree_constrained_kruskal(available_graph)
            self.available_graphs[team] = available_graph
            self.topology_graphs[team] = topology_graph

            if available_graph.number_of_nodes() == 0:
                continue
            if topology_graph.number_of_edges() < max(0, available_graph.number_of_nodes() - 1):
                logging.info(
                    "[Topology %s] available_links=%d, active_links=%d, graph may be disconnected or degree-limited",
                    team.name,
                    available_graph.number_of_edges(),
                    topology_graph.number_of_edges(),
                )
        return self.topology_graphs
