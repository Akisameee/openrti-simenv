import logging
import random
from collections import Counter
from itertools import combinations
from typing import TYPE_CHECKING, Dict, Iterable, Iterator, List, Optional, Tuple

import networkx as nx
from networkx.utils import UnionFind

from ...common import ProtocolType
from ...messages import HeartbeatMessage, TopologyLink, TopologyMessage
from ...mobility import Pose, Position
from ...radios import FrequencyBand
from ...units.common import UnitData, UnitType

if TYPE_CHECKING:
    from ...units import BaseUnit


class TopologyManager:
    """Base 协议的位置组网、频段规划及本地收发机分配。"""

    def __init__(self, unit: "BaseUnit") -> None:
        self.unit = unit
        if not unit.data.txids or not unit.data.rxids:
            raise ValueError(f"{unit.data.name} 缺少组网收发机")
        self.networking_txid = unit.data.txids[0]
        self.networking_rxid = unit.data.rxids[0]
        self.transceiver_ids = list(zip(unit.data.txids[1:], unit.data.rxids[1:]))
        self.radio_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
        self.active_incident_edges: set[Tuple[int, int]] = set()
        self.max_comm_range = unit.config.max_comm_range
        self.networking_freq_band = unit.team_config.networking_freq_band
        self.heartbeat_positions: Dict[int, Pose] = {}
        self.topology_message = TopologyMessage()
        self.topology_graph = nx.Graph(team=unit.data.team.name)
        self._freq_pool_cache: Dict[str, List[FrequencyBand]] = {}

    def set_radio_channel(self, txid: int, rxid: int, freq_band: FrequencyBand) -> None:
        """为目标分配信道"""
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        transmitter.freq_band = freq_band
        receiver.freq_band = freq_band
        transmitter.sync_attrs(self.unit.federate.ambassador, "freq_band")
        receiver.sync_attrs(self.unit.federate.ambassador, "freq_band")

    def unset_radio_channel(self, txid: int, rxid: int) -> None:
        """取消天线信道"""
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        transmitter.freq_band = FrequencyBand.empty()
        receiver.freq_band = FrequencyBand.empty()
        transmitter.sync_attrs(self.unit.federate.ambassador, "freq_band")
        receiver.sync_attrs(self.unit.federate.ambassador, "freq_band")

    def point_radio_channel(self, txid: int, rxid: int, target: Position) -> None:
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None:
            raise KeyError(f"找不到发射机 {txid}")
        if receiver is None:
            raise KeyError(f"找不到接收机 {rxid}")
        if transmitter.host_uid != self.unit.data.uid:
            raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
        if receiver.host_uid != self.unit.data.uid:
            raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
        azim_elev = self.unit.data.pose.azim_elev_to(target)
        transmitter.attitude.azim_elev = azim_elev
        receiver.attitude.azim_elev = azim_elev
        transmitter.sync_attrs(self.unit.federate.ambassador, "attitude")
        receiver.sync_attrs(self.unit.federate.ambassador, "attitude")

    def get_transceiver_count(self, unit_data: UnitData) -> int:
        return sum(self.get_transceiver_protocol_counts(unit_data).values())

    def get_transceiver_protocol_counts(self, unit_data: UnitData) -> Counter[ProtocolType]:
        protocol_counts: Counter[ProtocolType] = Counter()
        for txid, rxid in zip(unit_data.txids[1:], unit_data.rxids[1:]):
            transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
            receiver = self.unit.federate.radio_receivers.get_radio(rxid)
            if transmitter is None or receiver is None:
                continue
            if transmitter.protocol_type != receiver.protocol_type:
                raise ValueError(f"收发机 {txid}/{rxid} 的协议类型不一致")
            protocol_counts[transmitter.protocol_type] += 1
        return protocol_counts

    def is_link_compatible(
        self,
        unit_data_from: UnitData,
        unit_data_to: UnitData
    ) -> bool:
        if not unit_data_from.alive or not unit_data_to.alive:
            return False
        if unit_data_from.team != unit_data_to.team:
            return False
        if not unit_data_from.protocol_type.support(unit_data_to.protocol_type):
            return False
        from_protocols = self.get_transceiver_protocol_counts(unit_data_from)
        to_protocols = self.get_transceiver_protocol_counts(unit_data_to)
        return bool(from_protocols.keys() & to_protocols.keys())

    def iter_compatible_pairs(
        self,
        unit_datas: Iterable[UnitData]
    ) -> Iterator[Tuple[UnitData, UnitData]]:
        units = [unit_data for unit_data in unit_datas if unit_data is not None]
        for unit_data_from, unit_data_to in combinations(units, 2):
            if not self.is_link_compatible(unit_data_from, unit_data_to):
                continue
            yield unit_data_from, unit_data_to

    def check_link(
        self,
        unit_data_from: UnitData,
        unit_data_to: UnitData,
        distance: float | None = None
    ) -> bool:
        if not self.is_link_compatible(unit_data_from, unit_data_to):
            return False
        if distance is None:
            distance = unit_data_from.pose.distance(unit_data_to.pose)
        return distance < self.max_comm_range

    def build_available_graph(
        self,
        unit_datas: Iterable[UnitData]
    ) -> nx.Graph:
        known_units = sorted(
            [unit_data for unit_data in unit_datas if unit_data is not None and unit_data.alive],
            key=lambda unit_data: unit_data.uid,
        )
        graph = nx.Graph(team=self.unit.data.team.name)

        for unit_data in known_units:
            graph.add_node(
                unit_data.uid,
                unit_data=unit_data,
                max_degree=self.get_transceiver_count(unit_data),
                protocol_counts=self.get_transceiver_protocol_counts(unit_data),
            )

        for unit_data_from, unit_data_to in self.iter_compatible_pairs(known_units):
            distance = unit_data_from.pose.distance(unit_data_to.pose)
            if not self.check_link(unit_data_from, unit_data_to, distance):
                continue
            graph.add_edge(
                unit_data_from.uid,
                unit_data_to.uid,
                weight=distance,
                distance=distance,
                protocol_types=(
                    self.get_transceiver_protocol_counts(unit_data_from).keys()
                    & self.get_transceiver_protocol_counts(unit_data_to).keys()
                ),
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
        protocol_counts = {
            node: Counter(data.get("protocol_counts", {}))
            for node, data in graph.nodes(data=True)
        }
        union_find = UnionFind(graph.nodes())

        for u, v, data in edges:
            if degree_count[u] >= degree_limits.get(u, 0):
                continue
            if degree_count[v] >= degree_limits.get(v, 0):
                continue
            if union_find[u] == union_find[v]:
                continue

            protocol_type = next(
                (
                    protocol_type
                    for protocol_type in sorted(data.get("protocol_types", ()), key=lambda item: item.value)
                    if protocol_counts[u][protocol_type] > 0
                    and protocol_counts[v][protocol_type] > 0
                ),
                None,
            )
            if protocol_type is None:
                continue

            mst.add_edge(u, v, **data, protocol_type=protocol_type)
            degree_count[u] += 1
            degree_count[v] += 1
            protocol_counts[u][protocol_type] -= 1
            protocol_counts[v][protocol_type] -= 1
            union_find.union(u, v)

            if mst.number_of_edges() == graph.number_of_nodes() - 1:
                break

        return mst

    def on_receive_heartbeat(self, heartbeat_message: HeartbeatMessage) -> None:
        if not self.unit.alive or self.unit.data.type != UnitType.Command:
            return
        unit_data = self.unit.federate.unit_datas.uid_map[heartbeat_message.from_uid]
        if unit_data is None or not unit_data.alive or unit_data.team != self.unit.data.team:
            return
        self.heartbeat_positions[heartbeat_message.from_uid] = Pose.from_pos(
            heartbeat_message.to_position()
        )

    def on_receive_topology(self, topology_message: TopologyMessage) -> None:
        self.topology_message = topology_message
        self.apply_topology_message(topology_message)

    def get_transceiver_freq_band(
        self,
        unit_data_from: UnitData,
        unit_data_to: UnitData,
        protocol_type: ProtocolType,
    ) -> FrequencyBand:
        edge_data = self.topology_graph.get_edge_data(unit_data_from.uid, unit_data_to.uid)
        if edge_data is not None and "freq_band" in edge_data:
            freq_band = edge_data["freq_band"]
            if any(
                freq_range.protocol_type == protocol_type
                and freq_range.freq_min <= freq_band.freq_min
                and freq_range.freq_max >= freq_band.freq_max
                for freq_range in self.unit.team_config.freq_ranges
            ):
                return freq_band

        freq_ranges = [
            freq_range for freq_range in self.unit.team_config.freq_ranges
            if freq_range.protocol_type == protocol_type
        ]
        if not freq_ranges:
            raise ValueError(f"没有 {protocol_type.name} 对应的可用频段")

        freq_range = random.choice(freq_ranges)
        if freq_range.name not in self._freq_pool_cache:
            self._freq_pool_cache[freq_range.name] = [
                freq_band for freq_band in freq_range.band_split()
                if not freq_band.check_overlap(self.networking_freq_band)
            ]
        return random.choice(self._freq_pool_cache[freq_range.name])

    def build_known_unit_datas(self) -> List[UnitData]:
        team_unit_datas = self.unit.federate.unit_datas.get_units(
            team=self.unit.data.team,
            alive=True,
        )
        self.heartbeat_positions[self.unit.data.uid] = self.unit.data.pose.model_copy()

        known_unit_datas: List[UnitData] = []
        for unit_data in team_unit_datas:
            pose = self.heartbeat_positions.get(unit_data.uid)
            if pose is None:
                continue
            known_unit_data = unit_data.model_copy()
            known_unit_data.pose = pose.model_copy()
            known_unit_datas.append(known_unit_data)
        return known_unit_datas

    def update(self) -> Optional[TopologyMessage]:
        if not self.unit.alive or self.unit.data.type != UnitType.Command:
            return None
        known_unit_datas = self.build_known_unit_datas()
        available_graph = self.build_available_graph(known_unit_datas)
        topology_graph = self.degree_constrained_kruskal(available_graph)

        topology: Dict[int, List[TopologyLink]] = {
            uid: [] for uid in sorted(topology_graph.nodes())
        }

        for from_uid, to_uid in sorted(topology_graph.edges()):
            from_unit = topology_graph.nodes[from_uid]["unit_data"]
            to_unit = topology_graph.nodes[to_uid]["unit_data"]
            protocol_type = topology_graph.edges[from_uid, to_uid]["protocol_type"]
            freq_band = self.get_transceiver_freq_band(from_unit, to_unit, protocol_type)
            topology_graph.edges[from_uid, to_uid]["freq_band"] = freq_band
            topology[from_uid].append(
                TopologyLink(to_uid=to_uid, freq_band=freq_band)
            )
            topology[to_uid].append(
                TopologyLink(to_uid=from_uid, freq_band=freq_band)
            )

        topology_message = TopologyMessage(topology=topology)
        self.topology_message = topology_message
        logging.info(
            "%s 广播拓扑消息, nodes=%d edges=%d",
            self.unit.data.name,
            topology_graph.number_of_nodes(),
            topology_graph.number_of_edges(),
        )
        self.on_receive_topology(topology_message)
        self.topology_graph = topology_graph
        return topology_message

    def _get_freq_protocol_type(self, freq_band: FrequencyBand) -> ProtocolType:
        protocol_types = {
            freq_range.protocol_type
            for freq_range in self.unit.team_config.freq_ranges
            if freq_range.freq_min <= freq_band.freq_min
            and freq_range.freq_max >= freq_band.freq_max
        }
        if len(protocol_types) != 1:
            raise ValueError(f"频段 {freq_band} 无法映射到唯一协议")
        return protocol_types.pop()

    def _get_radio_pair_protocol(self, radio_ids: Tuple[int, int]) -> ProtocolType:
        txid, rxid = radio_ids
        transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
        receiver = self.unit.federate.radio_receivers.get_radio(rxid)
        if transmitter is None or receiver is None:
            raise KeyError(f"{self.unit.data.name} 找不到收发机 {txid}/{rxid}")
        if transmitter.protocol_type != receiver.protocol_type:
            raise ValueError(f"收发机 {txid}/{rxid} 的协议类型不一致")
        return transmitter.protocol_type

    def apply_topology_message(self, topology_message: TopologyMessage) -> None:
        desired_links = {
            link.to_uid: link.freq_band
            for link in topology_message.topology.get(self.unit.data.uid, [])
        }
        used_radio_ids = set()

        for edge in list(self.radio_map.keys()):
            to_uid = edge[1]
            if to_uid in desired_links:
                radio_ids = self.radio_map[edge]
                protocol_type = self._get_freq_protocol_type(desired_links[to_uid])
                if self._get_radio_pair_protocol(radio_ids) == protocol_type:
                    used_radio_ids.add(radio_ids)
                    continue
            txid, rxid = self.radio_map.pop(edge)
            self.unset_radio_channel(txid, rxid)
            self.active_incident_edges.discard(edge)
            logging.debug("%s 释放拓扑链路 %s 的收发机 %s/%s", self.unit.data.name, edge, txid, rxid)

        for to_uid, freq_band in sorted(desired_links.items()):
            edge = (self.unit.data.uid, to_uid)
            protocol_type = self._get_freq_protocol_type(freq_band)
            radio_ids = self.radio_map.get(edge)
            if radio_ids is None:
                radio_ids = next(
                    (
                        ids for ids in self.transceiver_ids
                        if ids not in used_radio_ids
                        and self._get_radio_pair_protocol(ids) == protocol_type
                    ),
                    None
                )
                if radio_ids is None:
                    logging.warning(
                        "%s 没有空闲的 %s 收发机来应用拓扑链路 %s",
                        self.unit.data.name,
                        protocol_type.name,
                        edge,
                    )
                    continue
                self.radio_map[edge] = radio_ids
                logging.debug("%s 为拓扑链路 %s 分配收发机 %s/%s", self.unit.data.name, edge, *radio_ids)

            txid, rxid = radio_ids
            transmitter = self.unit.federate.radio_transmitters.get_radio(txid)
            receiver = self.unit.federate.radio_receivers.get_radio(rxid)
            if transmitter is None or receiver is None:
                raise KeyError(f"{self.unit.data.name} 找不到收发机 {txid}/{rxid}")
            if transmitter.host_uid != self.unit.data.uid:
                raise ValueError(f"发射机 {txid} 不属于节点 {self.unit.data.uid}")
            if receiver.host_uid != self.unit.data.uid:
                raise ValueError(f"接收机 {rxid} 不属于节点 {self.unit.data.uid}")
            if (
                transmitter.freq_band != freq_band
                or receiver.freq_band != freq_band
            ):
                self.set_radio_channel(txid, rxid, freq_band)

            peer_unit = self.unit.federate.unit_datas.uid_map[to_uid]
            if peer_unit is not None:
                self.point_radio_channel(txid, rxid, peer_unit.pose)

            used_radio_ids.add(radio_ids)
            self.active_incident_edges.add(edge)
