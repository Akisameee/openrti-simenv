from rti1516e import AttributeHandle
from functools import cached_property
import logging
import multiprocessing
import threading
from typing import TYPE_CHECKING, Dict, Iterable, Optional, Set, Tuple, Type, Union

from hla import HLAFederate

from .geos import AsterGDEMQuerier
from .radios import (
    LinkData,
    LinkDataHandler,
    RadioManager,
    FrequencyBand,
    EmbeddedRadioDevice,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .radios.link import LinkKey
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
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler(
            after_add=self.after_radio_add,
            after_reflect=self.after_transmitter_reflect,
            after_remove=self.after_radio_remove,
            freq_ranges=config.freq_ranges,
        )
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler(
            after_add=self.after_radio_add,
            after_reflect=self.after_receiver_reflect,
            after_remove=self.after_radio_remove,
            freq_ranges=config.freq_ranges,
        )
        self.link_datas: LinkDataHandler = LinkDataHandler(freq_ranges=config.freq_ranges)

        self.barrier = barrier
        self.terminated: bool = False
        self.unit_updates: int = 0
        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(self.querier, config)

    def manages(self, data: Union[int, UnitData, LinkData]) -> bool:
        if isinstance(data, int):
            uid = data
        elif isinstance(data, UnitData):
            uid = data.uid
        elif isinstance(data, LinkData):
            uid = data.from_uid
        else:
            return False
        return uid % self.config.n_topology_federate == self.fid

    def build_link_data(
        self,
        from_uid: int,
        to_uid: int,
        freq_band: FrequencyBand,
        from_rxid: Optional[int] = None,
        to_rxid: Optional[int] = None,
        distance: Optional[float] = None,
    ) -> Optional[LinkData]:
        if from_rxid is None and to_rxid is None:
            return None
        from_unit = self.unit_datas.uid_map.get(from_uid)
        to_unit = self.unit_datas.uid_map.get(to_uid)
        if from_unit is None or to_unit is None:
            return None
        if distance is None:
            distance = from_unit.pose.distance(to_unit.pose)
        freq_band = freq_band.model_copy()
        return LinkData.model_construct_fast(
            name=f"{from_unit.name}<->{to_unit.name}",
            from_uid=from_uid,
            to_uid=to_uid,
            from_rxid=from_rxid,
            to_rxid=to_rxid,
            distance=distance,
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

    def _active_transmitters(self) -> Iterable[RadioTransmitter]:
        for transmitter in self.radio_transmitters.id_map.values():
            if transmitter.active:
                yield transmitter

    def _units_can_cache_path(self, from_unit: UnitData, to_unit: UnitData) -> tuple[bool, float]:
        if not from_unit.alive or not to_unit.alive:
            return False, 0.0
        distance = from_unit.pose.distance(to_unit.pose)
        return distance < self.config.max_comm_range, distance

    def _build_link_info(
        self,
        transmitter: RadioTransmitter,
        receiver: RadioReceiver,
        distance_cache: Optional[Dict[tuple[int, int], float]] = None,
    ) -> Optional[Tuple[LinkKey, dict[str, object]]]:
        if receiver.host_uid == transmitter.host_uid:
            return None
        tx_unit = self.unit_datas.uid_map.get(transmitter.host_uid)
        rx_unit = self.unit_datas.uid_map.get(receiver.host_uid)
        if tx_unit is None or rx_unit is None:
            return None
        from_uid, to_uid = sorted((receiver.host_uid, transmitter.host_uid))
        if not self.manages(from_uid):
            return None
        if distance_cache is None:
            distance_cache = {}
        edge = (from_uid, to_uid)
        distance = distance_cache.get(edge)
        if distance is None:
            can_cache, distance = self._units_can_cache_path(
                self.unit_datas.uid_map[from_uid],
                self.unit_datas.uid_map[to_uid],
            )
            if not can_cache:
                return None
            distance_cache[edge] = distance

        freq_band = receiver.freq_band.model_copy()
        link_info: dict[str, object] = {
            "from_uid": from_uid,
            "to_uid": to_uid,
            "freq_band": freq_band,
            "from_rxid": None,
            "to_rxid": None,
            "distance": distance,
        }
        if receiver.host_uid == from_uid:
            link_info["from_rxid"] = receiver.id
        else:
            link_info["to_rxid"] = receiver.id
        key: LinkKey = (from_uid, to_uid, freq_band.__tuple__())
        return key, link_info

    def _iter_link_infos_for_transmitter(
        self,
        transmitter: RadioTransmitter,
        distance_cache: Optional[Dict[tuple[int, int], float]] = None,
    ) -> Iterable[Tuple[LinkKey, dict[str, object]]]:
        tx_unit = self.unit_datas.uid_map.get(transmitter.host_uid)
        if tx_unit is None or not tx_unit.alive:
            return
        for receiver in self.radio_receivers.iter_overlapping(transmitter.freq_band):
            rx_unit = self.unit_datas.uid_map.get(receiver.host_uid)
            if rx_unit is None or not rx_unit.alive:
                continue
            link_info = self._build_link_info(transmitter, receiver, distance_cache)
            if link_info is not None:
                yield link_info

    def _iter_link_infos_for_receiver(
        self,
        receiver: RadioReceiver,
        distance_cache: Optional[Dict[tuple[int, int], float]] = None,
    ) -> Iterable[Tuple[LinkKey, dict[str, object]]]:
        rx_unit = self.unit_datas.uid_map.get(receiver.host_uid)
        if rx_unit is None or not rx_unit.alive:
            return
        for transmitter in self.radio_transmitters.iter_overlapping(receiver.freq_band):
            tx_unit = self.unit_datas.uid_map.get(transmitter.host_uid)
            if tx_unit is None or not tx_unit.alive:
                continue
            link_info = self._build_link_info(transmitter, receiver, distance_cache)
            if link_info is not None:
                yield link_info

    def _merge_link_info(
        self,
        desired: Dict[LinkKey, dict[str, object]],
        key: LinkKey,
        link_info: dict[str, object],
    ) -> None:
        merged = desired.setdefault(key, dict(link_info))
        for attr in ("from_rxid", "to_rxid"):
            value = link_info[attr]
            if value is not None:
                merged[attr] = value

    def _upsert_link_info(self, key: LinkKey, link_info: dict[str, object]) -> bool:
        link_data = self.link_datas.key_map.get(key)
        if link_data is None:
            link_data = self.build_link_data(**link_info)
            if link_data is None:
                return False
            self.add_link(link_data)
            return True

        changed_attrs: Set[str] = set()
        self.link_datas._unindex_link(link_data)
        for attr in ("from_rxid", "to_rxid"):
            value = link_info[attr]
            if value is None or getattr(link_data, attr, None) == value:
                continue
            setattr(link_data, attr, value)
            changed_attrs.add(attr)
        self.link_datas._index_link(link_data)
        if changed_attrs:
            link_data.sync_attrs(self.ambassador, changed_attrs)
        return True

    def _sync_transmitter_links(
        self,
        transmitter: RadioTransmitter,
        distance_cache: Optional[Dict[tuple[int, int], float]] = None,
    ) -> None:
        for key, link_info in self._iter_link_infos_for_transmitter(transmitter, distance_cache):
            self._upsert_link_info(key, link_info)

    def _sync_receiver_links(
        self,
        receiver: RadioReceiver,
        distance_cache: Optional[Dict[tuple[int, int], float]] = None,
    ) -> None:
        for key, link_info in self._iter_link_infos_for_receiver(receiver, distance_cache):
            self._upsert_link_info(key, link_info)

    def _sync_exact_link_info(self, key: LinkKey, link_info: dict[str, object]) -> None:
        link_data = self.link_datas.key_map.get(key)
        if link_data is None:
            link_data = self.build_link_data(**link_info)
            if link_data is not None:
                self.add_link(link_data)
            return
        if (
            link_data.from_rxid == link_info["from_rxid"]
            and link_data.to_rxid == link_info["to_rxid"]
        ):
            return
        self.remove_link(link_data)
        new_link_data = self.build_link_data(**link_info)
        if new_link_data is not None:
            self.add_link(new_link_data)

    def reconcile_links(self) -> None:
        desired: Dict[LinkKey, dict[str, object]] = {}
        distance_cache: Dict[tuple[int, int], float] = {}
        for transmitter in self._active_transmitters():
            for key, link_info in self._iter_link_infos_for_transmitter(transmitter, distance_cache):
                self._merge_link_info(desired, key, link_info)

        for key, link_data in list(self.link_datas.key_map.items()):
            if key not in desired:
                self.remove_link(link_data)

        for key, link_info in desired.items():
            self._sync_exact_link_info(key, link_info)

    def _radio_index_attrs_changed(
        self,
        radio_type: Type[EmbeddedRadioDevice],
        attr_values: Dict[AttributeHandle, bytes],
    ) -> bool:
        if radio_type == RadioTransmitter:
            return self.radio_transmitters._index_attrs_changed(attr_values)
        elif radio_type == RadioReceiver:
            return self.radio_receivers._index_attrs_changed(attr_values)
        return False

    def after_radio_add(self, radio: RadioTransmitter | RadioReceiver) -> None:
        if isinstance(radio, RadioTransmitter) and radio.active:
            self._sync_transmitter_links(radio)
        elif isinstance(radio, RadioReceiver) and radio.active:
            self._sync_receiver_links(radio)

    def after_radio_remove(self, radio: RadioTransmitter | RadioReceiver) -> None:
        return

    def after_transmitter_reflect(
        self,
        transmitter: RadioTransmitter,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if not self._radio_index_attrs_changed(RadioTransmitter, attr_values):
            return
        if transmitter.active:
            self._sync_transmitter_links(transmitter)

    def after_receiver_reflect(
        self,
        receiver: RadioReceiver,
        attr_values: Dict[AttributeHandle, bytes],
    ) -> None:
        if not self._radio_index_attrs_changed(RadioReceiver, attr_values):
            return
        if receiver.active:
            self._sync_receiver_links(receiver)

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

            self.reconcile_links()
            self.time_advance(target_time, wait=False)

            n_link_updates, max_link_updates, total_link_updates = 0, len(self.link_datas), 0
            while not self.time_granted:
                if n_link_updates >= max_link_updates:
                    if self.unit_updates == 0:
                        self.evoke_all_callbacks(0.01)
                        continue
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
