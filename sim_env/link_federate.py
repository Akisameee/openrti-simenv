import logging
import multiprocessing
import threading
from typing import TYPE_CHECKING, Dict, Optional, Set, Tuple, Union

from rti1516e import FederateHandle

from hla import HLAFederate

from .geos import AsterGDEMQuerier
from .interactions import ReceiveTransmitRequest, TransmitRequest
from .links.base import LinkData
from .links.handlers import LinkDataHandler, LinkHandler
from .links.link import Link
from .radios import AntennaType, RadioManager
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .configs import SimulationConfig


class LinkFederate(HLAFederate):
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
            name=f"{config.federation_name}_LinkFederate_{fid}",
            rtinode_address=config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler(
            config.unit_datas,
            after_reflect=self.after_unit_reflect,
            after_remove=self.after_unit_remove,
        )
        self.link_datas: LinkDataHandler = LinkDataHandler(
            config.link_datas,
            after_reflect_init=self.after_link_reflect_init,
        )
        self.links: LinkHandler = LinkHandler()
        self.networking_links: LinkHandler = LinkHandler()
        self.managed_links: Dict[Tuple[int, int, int], LinkData] = {}

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier)

        self.barrier = barrier
        self.terminated = False

    def manages(self, data: Union[int, UnitData, LinkData]) -> bool:
        if isinstance(data, int):
            uid = data
        elif isinstance(data, UnitData):
            uid = data.uid
        else:
            uid = data.from_uid
        return uid % self.config.n_link_federate == self.fid

    def is_networking_link_data(self, link_data: LinkData) -> bool:
        return bool(link_data.name and link_data.name.endswith("-omni"))

    def iter_transceiver_channels(self, unit_data: UnitData):
        for antenna in unit_data.antennas:
            if antenna.type != AntennaType.TRANSCEIVER:
                continue
            if antenna.freq in {None, 0}:
                continue
            if antenna.target_uid is None or antenna.target_uid < 0:
                continue
            yield int(antenna.freq), int(antenna.target_uid)

    def register_managed_link(self, link_data: LinkData) -> None:
        self.register_instance(link_data)
        logging.debug(
            "注册收发链路实例: (%s, %s, %s)",
            link_data.from_uid,
            link_data.to_uid,
            link_data.freq,
        )
        link_data.sync_attrs(self.ambassador, "*")
        self.link_datas.add_local(link_data)
        self.links.add(Link(self, link_data))
        self.managed_links[(link_data.from_uid, link_data.to_uid, link_data.freq)] = link_data

    def delete_managed_link(self, link_data: LinkData) -> None:
        self.managed_links.pop((link_data.from_uid, link_data.to_uid, link_data.freq), None)
        self.links.remove(link_data.freq, (link_data.from_uid, link_data.to_uid))
        self.link_datas.pop(link_data._instance_handle, None)
        self.link_datas.remove_local(link_data)
        self.delete_instance(link_data)

    def sync_transceiver_links_for_unit(self, unit_data: UnitData) -> None:
        unit_channels: Dict[int, Set[int]] = {}
        candidate_uids: Set[int] = set()

        for freq, target_uid in self.iter_transceiver_channels(unit_data):
            candidate_uids.add(target_uid)
            unit_channels.setdefault(target_uid, set()).add(freq)

        for from_uid, to_uid, _ in self.managed_links:
            if from_uid == unit_data.uid:
                candidate_uids.add(to_uid)
            elif to_uid == unit_data.uid:
                candidate_uids.add(from_uid)

        for other_unit in self.unit_datas.available_units:
            if other_unit.uid == unit_data.uid:
                continue
            if any(target_uid == unit_data.uid for _, target_uid in self.iter_transceiver_channels(other_unit)):
                candidate_uids.add(other_unit.uid)

        for other_uid in sorted(candidate_uids):
            from_uid, to_uid = sorted((unit_data.uid, other_uid))
            if not self.manages(from_uid):
                continue

            existing_freqs = {
                freq
                for edge_from_uid, edge_to_uid, freq in self.managed_links
                if edge_from_uid == from_uid and edge_to_uid == to_uid
            }

            other_unit = self.unit_datas.uid_map[other_uid]
            desired_freqs: Set[int] = set()
            if other_unit is not None:
                other_freqs = {
                    freq
                    for freq, target_uid in self.iter_transceiver_channels(other_unit)
                    if target_uid == unit_data.uid
                }
                desired_freqs = unit_channels.get(other_uid, set()) & other_freqs

            for freq in sorted(existing_freqs - desired_freqs):
                link_data = self.managed_links.get((from_uid, to_uid, freq))
                if link_data is not None:
                    self.delete_managed_link(link_data)

            if other_unit is None:
                continue

            from_unit = self.unit_datas.uid_map[from_uid]
            to_unit = self.unit_datas.uid_map[to_uid]
            if from_unit is None or to_unit is None:
                continue

            for freq in sorted(desired_freqs - existing_freqs):
                self.register_managed_link(
                    LinkData.model_construct_fast(
                        name=f"{from_unit.name}-{to_unit.name}-{freq}-trx",
                        from_uid=from_uid,
                        to_uid=to_uid,
                        protocol_type=from_unit.protocol_type,
                        distance=from_unit.pose.distance(to_unit.pose),
                        active=True,
                        freq=freq,
                    )
                )

    def after_link_reflect_init(self, link_data: LinkData) -> None:
        if not self.manages(link_data):
            return
        edge = (link_data.from_uid, link_data.to_uid)
        if self.is_networking_link_data(link_data):
            if self.networking_links.get(link_data.freq, edge) is None:
                self.networking_links.add(Link(self, link_data))
            return
        self.aquire_attr_ownership(link_data, {"path_loss", "sinr"}, "request")
        if self.links.get(link_data.freq, edge) is None:
            self.links.add(Link(self, link_data))

    def after_unit_reflect(self, unit_data: UnitData, attr_values) -> None:
        if any(
            attr_name in {"antennas"}
            for attr_handle in attr_values
            for attr_name in [UnitData._handles_to_attrs.get(attr_handle)]
        ):
            self.sync_transceiver_links_for_unit(unit_data)

    def after_unit_remove(self, unit_data: UnitData) -> None:
        for link in list(self.networking_links.values()):
            if unit_data.uid in link.edge:
                self.networking_links.remove(link.data.freq, link.edge)
        for key, link_data in list(self.managed_links.items()):
            if unit_data.uid in key[:2]:
                self.delete_managed_link(link_data)

    def _rti_register(self) -> None:
        self.register_class(UnitData, publish=None, subscribe="*")
        self.bind_discover_instance(UnitData, self.unit_datas.on_discover)
        self.bind_remove_instance(UnitData, self.unit_datas.on_remove)
        self.bind_reflect_attributes(UnitData, self.unit_datas.on_reflect)

        self.register_class(LinkData, publish="*", subscribe="*")
        self.bind_discover_instance(LinkData, self.link_datas.on_discover)
        self.bind_remove_instance(LinkData, self.link_datas.on_remove)
        self.bind_reflect_attributes(LinkData, self.link_datas.on_reflect)

        self.register_interaction(TransmitRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(TransmitRequest, TransmitRequest.on_receive)
        self.register_interaction(ReceiveTransmitRequest, publish=True, subscribe=False)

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
        for unit_data in self.unit_datas.available_units:
            self.sync_transceiver_links_for_unit(unit_data)

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info("初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated:
            self.evoke_all_callbacks()
            target_time = self.time + self.config.update_interval
            if target_time > self.config.max_run_time:
                break

            self.next_message_advance(target_time, wait=False)
            while not self.time_granted:
                for link in list(self.links.values()):
                    link.update()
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
            name=f"{config.federation_name}_LinkFederate_{fid}",
        )
