from rti1516e import (
    AttributeHandle,
)
import logging
import multiprocessing
import threading
from itertools import combinations
from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, Union, Optional, Tuple

from hla import HLAFederate

from .base import Team
from .geos import AsterGDEMQuerier
from .links import LinkData, LinkDataHandler, LinkType
from .radios import (
    RadioManager,
    FrequencyBand,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .configs import SimulationConfig

PendingLinkKey = Tuple[int, int, Tuple[int, int]]


@dataclass
class PendingRadioEndpoint:
    host_uid: int
    target_uid: int
    freq_band: FrequencyBand
    txid: Optional[int] = None
    rxid: Optional[int] = None

    @property
    def complete(self) -> bool:
        return self.txid is not None and self.rxid is not None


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
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler(
            after_add=self.after_transmitter_add,
            after_reflect=self.after_transmitter_reflect,
            after_remove=self.after_transmitter_remove,
        )
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler(
            after_add=self.after_receiver_add,
            after_reflect=self.after_receiver_reflect,
            after_remove=self.after_receiver_remove,
        )
        self.link_datas: LinkDataHandler = LinkDataHandler()
        # 记录正在建立的链路，键为 (host_uid, target_uid, freq_band)，值为该端收发机状态
        self.building_links: Dict[PendingLinkKey, PendingRadioEndpoint] = {}

        self.barrier = barrier
        self.terminated: bool = False
        self.unit_updates: int = 0
        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)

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
        from_txid: int,
        from_rxid: int,
        to_txid: int,
        to_rxid: int,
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
            from_txid=from_txid,
            from_rxid=from_rxid,
            to_txid=to_txid,
            to_rxid=to_rxid,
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

            network_links = self.link_datas.get_type_links(LinkType.NETWORKING)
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
                if not from_unit.txids:
                    raise ValueError(f"{from_unit.name} 缺少组网发射机")
                if not from_unit.rxids:
                    raise ValueError(f"{from_unit.name} 缺少组网接收机")
                if not to_unit.txids:
                    raise ValueError(f"{to_unit.name} 缺少组网发射机")
                if not to_unit.rxids:
                    raise ValueError(f"{to_unit.name} 缺少组网接收机")
                link_data = self.build_link_data(
                    from_uid,
                    to_uid,
                    from_unit.txids[0],
                    from_unit.rxids[0],
                    to_unit.txids[0],
                    to_unit.rxids[0],
                    networking_freq_band,
                    LinkType.NETWORKING
                )
                if link_data is not None:
                    self.add_link(link_data)

    # --- 传输链路更新 ---
    def check_radio(
        self,
        radio: Union[RadioTransmitter, RadioReceiver],
    ) -> Optional[PendingLinkKey]:
        if not radio.working:
            return None
        return (radio.host_uid, radio.target_uid, radio.freq_band.__tuple__())

    def _refresh_pending_endpoint(self, key: PendingLinkKey) -> Optional[PendingRadioEndpoint]:
        host_uid, target_uid, freq_band_tuple = key
        freq_band = FrequencyBand.model_construct_fast(
            freq_min=freq_band_tuple[0],
            freq_max=freq_band_tuple[1],
        )
        transmitter = self.radio_transmitters.get_target_radio(host_uid, target_uid, freq_band)
        receiver = self.radio_receivers.get_target_radio(host_uid, target_uid, freq_band)
        if transmitter is None and receiver is None:
            self.building_links.pop(key, None)
            return None

        endpoint = PendingRadioEndpoint(
            host_uid=host_uid,
            target_uid=target_uid,
            freq_band=freq_band,
            txid=transmitter.txid if transmitter is not None else None,
            rxid=receiver.rxid if receiver is not None else None,
        )
        self.building_links[key] = endpoint
        return endpoint

    def _peer_key(self, key: PendingLinkKey) -> PendingLinkKey:
        host_uid, target_uid, freq_band = key
        return target_uid, host_uid, freq_band

    def _build_transmit_link_data(
        self,
        endpoint: PendingRadioEndpoint,
        peer_endpoint: PendingRadioEndpoint,
    ) -> Optional[LinkData]:
        from_uid, to_uid = sorted((endpoint.host_uid, peer_endpoint.host_uid))
        endpoints = {
            endpoint.host_uid: endpoint,
            peer_endpoint.host_uid: peer_endpoint,
        }
        from_endpoint = endpoints[from_uid]
        to_endpoint = endpoints[to_uid]
        if (
            from_endpoint.txid is None
            or from_endpoint.rxid is None
            or to_endpoint.txid is None
            or to_endpoint.rxid is None
        ):
            return None
        return self.build_link_data(
            from_uid,
            to_uid,
            from_endpoint.txid,
            from_endpoint.rxid,
            to_endpoint.txid,
            to_endpoint.rxid,
            endpoint.freq_band,
            LinkType.TRANSMIT
        )

    def _try_activate_link(self, key: PendingLinkKey) -> None:
        endpoint = self.building_links.get(key)
        if endpoint is None or not endpoint.complete:
            return

        peer_key = self._peer_key(key)
        peer_endpoint = self.building_links.get(peer_key)
        if peer_endpoint is None or not peer_endpoint.complete:
            return

        from_uid, _ = sorted((endpoint.host_uid, peer_endpoint.host_uid))
        if not self.manages(from_uid):
            return

        link_data = self.link_datas.get_tx_endpoint_peer(
            endpoint.txid,
            endpoint.target_uid,
        )
        if link_data is not None:
            return

        link_data = self._build_transmit_link_data(endpoint, peer_endpoint)
        if link_data is not None:
            self.building_links.pop(key, None)
            self.building_links.pop(peer_key, None)
            self.add_link(link_data)

    def _activate_radio(self, radio: Union[RadioTransmitter, RadioReceiver]) -> None:
        key = self.check_radio(radio)
        if key is None:
            return
        from_uid, _ = sorted((radio.host_uid, radio.target_uid))
        if not self.manages(from_uid):
            return
        self._refresh_pending_endpoint(key)
        self._try_activate_link(key)

    def _refresh_peer_pending_from_link(self, link_data: LinkData, host_uid: int) -> None:
        if host_uid == link_data.from_uid:
            peer_key = (link_data.to_uid, link_data.from_uid, link_data.freq_band.__tuple__())
        else:
            peer_key = (link_data.from_uid, link_data.to_uid, link_data.freq_band.__tuple__())
        self._refresh_pending_endpoint(peer_key)

    def _deactivate_radio(self, radio: Union[RadioTransmitter, RadioReceiver]) -> None:
        key = self.check_radio(radio)
        if key is None:
            return
        self._deactivate_radio_key(key, radio)

    def _deactivate_radio_key(
        self,
        key: PendingLinkKey,
        radio: Union[RadioTransmitter, RadioReceiver],
    ) -> None:
        host_uid, target_uid, _ = key

        if isinstance(radio, RadioTransmitter):
            link_data = self.link_datas.get_tx_endpoint_peer(
                radio.txid,
                target_uid,
            )
        else:
            link_data = self.link_datas.get_rx_endpoint_peer(
                radio.rxid,
                target_uid,
            )

        if link_data is not None:
            self.remove_link(link_data)
            self._refresh_peer_pending_from_link(link_data, host_uid)

        self._refresh_pending_endpoint(key)

    def _radio_target_attrs_changed(
        self,
        radio_cls: type,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> bool:
        return bool({
            radio_cls._attrs_to_handles["target_uid"],
            radio_cls._attrs_to_handles["freq_band"],
        } & set(attr_values))

    def after_transmitter_add(self, transmitter: RadioTransmitter) -> None:
        self._activate_radio(transmitter)

    def after_receiver_add(self, receiver: RadioReceiver) -> None:
        self._activate_radio(receiver)

    def after_transmitter_remove(self, transmitter: RadioTransmitter) -> None:
        self._deactivate_radio(transmitter)

    def after_receiver_remove(self, receiver: RadioReceiver) -> None:
        self._deactivate_radio(receiver)

    def after_transmitter_reflect(
        self,
        old_target_key: Optional[PendingLinkKey],
        transmitter: RadioTransmitter,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if not self._radio_target_attrs_changed(RadioTransmitter, attr_values):
            return
        if old_target_key is not None:
            self._deactivate_radio_key(old_target_key, transmitter)
        self._activate_radio(transmitter)

    def after_receiver_reflect(
        self,
        old_target_key: Optional[PendingLinkKey],
        receiver: RadioReceiver,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if not self._radio_target_attrs_changed(RadioReceiver, attr_values):
            return
        if old_target_key is not None:
            self._deactivate_radio_key(old_target_key, receiver)
        self._activate_radio(receiver)

    def after_unit_reflect(self, unit_data: UnitData, attr_values: Dict[AttributeHandle, bytes]) -> None:
        self.unit_updates += 1

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(RadioTransmitter, publish=None, subscribe="*")
        self.bind_discover_instance(RadioTransmitter, self.radio_transmitters.on_discover)
        self.bind_remove_instance(RadioTransmitter, self.radio_transmitters.on_remove)
        self.bind_reflect_attributes(RadioTransmitter, self.radio_transmitters.on_reflect)
        self.register_class(RadioReceiver, publish=None, subscribe="*")
        self.bind_discover_instance(RadioReceiver, self.radio_receivers.on_discover)
        self.bind_remove_instance(RadioReceiver, self.radio_receivers.on_remove)
        self.bind_reflect_attributes(RadioReceiver, self.radio_receivers.on_reflect)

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

            n_link_updates, max_link_updates, total_link_updates = 0, len(self.link_datas), 0
            while not self.time_granted:
                if n_link_updates >= max_link_updates:
                    if self.unit_updates == 0:
                        self.evoke_all_callbacks(0.01)
                        continue
                    else:
                        n_link_updates, max_link_updates = 0, len(self.link_datas)
                        self.unit_updates = 0
                else:
                    link_data = self.link_datas.get_least_recent_updated()
                    if link_data is not None:
                        self.update_link(link_data)
                        n_link_updates += 1
                        total_link_updates += 1
                    self.evoke_all_callbacks()
            
            logging.info(
                "已推进到 %.4fs, 更新链路 %d 次, 当前链路 %d 条",
                self.time, total_link_updates, len(self.link_datas)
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
