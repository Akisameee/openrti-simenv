import logging
import multiprocessing
import threading
from collections import deque
from typing import TYPE_CHECKING, Dict, Optional, Tuple, Union, Deque

from rti1516e import FederateHandle

from hla import HLAFederate

from .geos import AsterGDEMQuerier
from .interactions import RadioEmission, ReceiveTransmitRequest, TransmitRequest
from .links.base import LinkData
from .links.handlers import LinkDataHandler, LinkHandler
from .links.link import Link
from .messages import MessageType
from .radios import (
    RadioManager,
    RadioReceiver,
    RadioReceiverHandler,
    RadioTransmitter,
    RadioTransmitterHandler,
)
from .units import UnitData, UnitDataHandler

if TYPE_CHECKING:
    from .configs import SimulationConfig


class TransmitFederate(HLAFederate):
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
            name=f"{config.federation_name}_TransmitFederate_{fid}",
            rtinode_address=config.rtinode_address,
        )
        self.handle: Optional[FederateHandle] = None

        self.unit_datas: UnitDataHandler = UnitDataHandler()
        self.radio_transmitters: RadioTransmitterHandler = RadioTransmitterHandler()
        self.radio_receivers: RadioReceiverHandler = RadioReceiverHandler()
        self.link_datas: LinkDataHandler = LinkDataHandler(
            after_add=self.after_link_add,
            after_remove=self.after_link_remove
        )
        self.links: LinkHandler = LinkHandler()
        self.pending_transmit_requests: Deque[TransmitRequest] = deque()

        self.querier = AsterGDEMQuerier()
        self.radio_manager = RadioManager(
            self.querier,
            config.radio_propagation_speed_mps,
            config.radio_noise_figure_db,
            config.freq_ranges,
        )

        self.barrier = barrier
        self.terminated = False

    def manages(self, data: Union[int, UnitData, LinkData]) -> bool:
        if isinstance(data, int): uid = data
        elif isinstance(data, UnitData): uid = data.uid
        else: uid = data.from_uid
        return uid % self.config.n_transmit_federate == self.fid
    
    def after_link_add(self, link_data: LinkData) -> None:
        if self.manages(link_data.from_uid) or self.manages(link_data.to_uid):
            self.links[link_data.endpoint_pair] = Link(self, link_data)

    def after_link_remove(self, link_data: LinkData) -> None:
        if self.manages(link_data.from_uid) or self.manages(link_data.to_uid):
            del self.links[link_data.endpoint_pair]

    def queue_transmit_request(self, request: TransmitRequest) -> None:
        if not self.manages(request.from_uid):
            return
        self.pending_transmit_requests.append(request)

    def queue_radio_emission(self, emission: RadioEmission) -> None:
        self.radio_manager.add_active_emission(emission)

    def _process_pending_transmit_requests(self) -> None:
        while self.pending_transmit_requests:
            request = self.pending_transmit_requests.popleft()
            emissions: Dict[int, RadioEmission] = {}

            links = self.links.get_endpoint_links(request.from_txid)
            if request.message_type in {MessageType.HEARTBEAT, MessageType.TOPOLOGY}:
                for link in links:
                    if link.data.from_uid == request.from_uid:
                        link.transmit(request, link.get_emission(request, emissions, False), False)
                    elif link.data.to_uid == request.from_uid:
                        link.transmit(request, link.get_emission(request, emissions, True), True)
                continue

            for link in links:
                if link.data.to_uid in request.next_hops and link.data.from_uid == request.from_uid:
                    link.transmit(request, link.get_emission(request, emissions, False), False)
                if link.data.from_uid in request.next_hops and link.data.to_uid == request.from_uid:
                    link.transmit(request, link.get_emission(request, emissions, True), True)

    def add_link(self, link_data: LinkData) -> None:
        self.register_instance(link_data)
        logging.debug(
            "注册收发链路实例: (%s, %s, %s)",
            link_data.from_uid,
            link_data.to_uid,
            link_data.freq_band,
        )
        link_data.sync_attrs(self.ambassador, "*")
        self.link_datas[link_data._instance_handle] = link_data
        self.links[link_data.endpoint_pair] = Link(self, link_data)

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

        self.register_class(LinkData, publish="*", subscribe="*")
        self.bind_discover_instance(LinkData, self.link_datas.on_discover)
        self.bind_remove_instance(LinkData, self.link_datas.on_remove)
        self.bind_reflect_attributes(LinkData, self.link_datas.on_reflect)

        self.register_interaction(TransmitRequest, publish=False, subscribe=True)
        self.bind_receive_interaction(TransmitRequest, TransmitRequest.on_receive)
        self.register_interaction(RadioEmission, publish=True, subscribe=True)
        self.bind_receive_interaction(RadioEmission, RadioEmission.on_receive)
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

        self.enable_time_constrained()
        self.enable_time_regulation(self.config.lookahead)
        self.evoke_all_callbacks()
        logging.info("初始化完成")

    def _run(self) -> None:
        self.initialize()
        self.wait_sync_point("InitComplete")

        while not self.terminated:
            self.evoke_all_callbacks()
            self._process_pending_transmit_requests()
            target_time = self.time + self.config.update_interval
            if target_time > self.config.max_run_time:
                break

            self.next_message_advance(target_time)
            self._process_pending_transmit_requests()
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
            name=f"{config.federation_name}_TransmitFederate_{fid}",
        )
