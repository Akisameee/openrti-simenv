"""Run the OLSRv2 control plane on the local scheduler and radios."""
from dataclasses import dataclass
from functools import partial
from ipaddress import IPv4Address
import logging
from math import inf
from random import Random
from typing import TYPE_CHECKING, Callable, ClassVar, Sequence

from scapy.layers.inet import IP, UDP
from scapy.utils import mac2str
from simpy.events import Event

from ...common import ProtocolType
from ...messages import Message
from ..common import ProtocolComponent, ReceivedFrame, ScheduledFrame
from .codec import decode_frame, encode_frames
from .message import ControlFrame, HelloMessage, ManetMessage, ManetPacket, TCMessage
from .router import OLSRv2Router
from .topology import Topology

if TYPE_CHECKING:
    from ...units import NetworkInterface
    from ..manager import ProtocolManager


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ProtocolInterface:
    network: 'NetworkInterface'
    source_ip: IPv4Address
    rng: Random
    last_hello: float = -inf
    last_hello_tx: float = -inf
    last_tc_tx: float = -inf
    tx_available: float = -inf
    hello_event: Event | None = None


class OLSRv2Protocol(ProtocolComponent):
    protocol_type: ClassVar[ProtocolType] = ProtocolType.OLSRv2

    def __init__(self, manager: 'ProtocolManager') -> None:
        # Scene schemas import the protocol registry during module initialization.
        from ...schemas.config import validate_network_interface

        super().__init__(manager)
        data = manager.unit.data
        config = manager.unit.team_config.olsrv2_config
        if config is None or not data.network_interfaces:
            raise ValueError('OLSRv2 requires team protocol parameters and local interfaces')
        self.config = config
        seed = f'{config.random_seed}:{manager.owner}'
        self._rng = Random(f'{seed}:None')
        self.interfaces = {
            network.name: ProtocolInterface(
                network, validate_network_interface(network), Random(f'{seed}:{network.name}')
            )
            for network in data.network_interfaces
        }
        self._rx_interfaces = {
            interface.network.rxid: interface
            for interface in self.interfaces.values()
        }
        self.topology = Topology(
            originator=min(interface.source_ip for interface in self.interfaces.values()),
            metric_type=config.metric_type,
            default_in_metric=config.default_in_metric,
            will_flooding=config.will_flooding,
            will_routing=config.will_routing,
            n_hold_time=config.n_hold_time,
            i_hold_time=config.i_hold_time,
            tc_parameters=config.tc_parameters,
        )
        for name, interface in self.interfaces.items():
            self.topology.add_interface(
                name,
                interface.network.addresses,
                parameters=config.hello_parameters,
                now=self.now,
            )
        self.router = OLSRv2Router(self.topology)
        self.started = False
        self._hello_state = None
        self._tc_state = False, self.topology.ansn
        self._tc_event: Event | None = None
        self._expiry_event: Event | None = None

    @property
    def now(self) -> float:
        return self.manager.clock.monotonic_time

    def start(self) -> None:
        if self.started or not self.manager.unit.alive:
            return
        now = self.now
        self.topology.expire(now)
        self.started = True
        self._hello_state = self._hello_signature(now)
        for interface in self.interfaces.values():
            self._schedule_hello(interface, now, periodic=True)
        self._refresh_timers()
        logger.info('[olsrv2] START owner=%d originator=%s', self.manager.owner, self.topology.originator)

    def reset(self) -> None:
        self.started = False
        for interface in self.interfaces.values():
            interface.hello_event = None
        self._tc_event = None
        self._expiry_event = None
        self._tc_state = False, self.topology.ansn
        logger.info('[olsrv2] STOP owner=%d', self.manager.owner)

    def encode(self, message: Message) -> bytes:
        raise NotImplementedError('OLSRv2 application traffic is not implemented')

    def receive(self, frame: ReceivedFrame) -> None:
        if not self.started:
            return
        interface = self._rx_interfaces.get(frame.receive_rxid)
        if interface is None:
            self._drop('unknown_receiver')
            return
        try:
            control_frame = decode_frame(frame.payload)
            source = self._receive_source(control_frame, interface.network.mtu)
        except ValueError as error:
            self._drop('invalid_frame', error)
            return

        now = self.now
        forwards: dict[str, list[TCMessage]] = {}
        for message in control_frame[ManetPacket].messages:
            if isinstance(message, HelloMessage):
                self.topology.receive_hello(
                    message, interface_id=interface.network.name, source_address=source, now=now,
                )
            elif isinstance(message, TCMessage):
                result = self.topology.receive_tc(
                    message, interface_id=interface.network.name, source_address=source, now=now,
                )
                if result.interfaces:
                    forwarded = message.forwarded()
                    for name in result.interfaces:
                        forwards.setdefault(name, []).append(forwarded)

        if forwards:
            target_time = now + self._rng.uniform(0, self.config.forward_jitter)
            for name, messages in forwards.items():
                self._transmit(self.interfaces[name], messages, target_time)
        self._refresh_timers()

    def _receive_source(self, frame: ControlFrame, mtu: int) -> IPv4Address:
        from ...schemas.config import usable_ipv4

        ip, udp = frame[IP], frame[UDP]
        if (
            ip.dst != str(self.config.control_ip)
            or frame.dst != self.config.control_mac
            or ip.ttl != 1
        ):
            raise ValueError('unexpected control destination or TTL')
        if udp.sport != self.config.control_port or udp.dport != self.config.control_port:
            raise ValueError('unexpected control UDP port')
        if ip.len > mtu:
            raise ValueError('control frame exceeds receiving interface MTU')
        mac = mac2str(frame.src)
        if mac[0] & 1 or not any(mac):
            raise ValueError('invalid control source MAC')
        return usable_ipv4(ip.src)

    def _schedule_timer(self, deadline: float, callback: Callable[[Event], None]) -> Event:
        env = self.manager.env
        event = env.timeout(max(0.0, deadline - env.now), value=deadline)
        event.callbacks.append(callback)
        return event

    def _schedule_hello(self, interface: ProtocolInterface, now: float, *, periodic: bool) -> None:
        jitter = self.config.hp_jitter if periodic else self.config.ht_jitter
        earliest = max(now, interface.last_hello + self.config.hello_parameters.hello_min_interval)
        deadline = earliest + interface.rng.uniform(0, jitter)
        if interface.hello_event is None or deadline < interface.hello_event.value:
            interface.hello_event = self._schedule_timer(deadline, partial(self._publish_hello, interface, periodic))

    def _hello_signature(self, now: float) -> tuple:
        # Refreshing a deadline alone does not trigger a HELLO.
        links = tuple(
            frozenset(
                (link.neighbor_addresses, link.status(now), link.in_metric, link.out_metric)
                for link in self.topology.links(name)
            )
            for name in self.interfaces
        )
        neighbors = frozenset(
            (n.addresses, n.symmetric, n.in_metric, n.out_metric, n.flooding_mpr, n.routing_mpr)
            for n in self.topology.neighbors
        )
        willingness = self.topology.will_flooding, self.topology.will_routing
        return links, neighbors, frozenset(self.topology.lost_neighbors), willingness

    def _refresh_timers(self) -> None:
        now = self.now
        hello_state = self._hello_signature(now)
        if hello_state != self._hello_state:
            self._hello_state = hello_state
            logger.info(
                '[olsrv2] NEIGHBOR owner=%d symmetric=%s flooding_mprs=%s routing_mprs=%s',
                self.manager.owner,
                sorted(str(n.originator) for n in self.topology.neighbors if n.symmetric),
                sorted(map(str, self.topology.flooding_mprs())),
                sorted(map(str, self.topology.routing_mprs())),
            )
            for interface in self.interfaces.values():
                self._schedule_hello(interface, now, periodic=False)

        tc_state = self.topology.tc_required, self.topology.ansn
        if not tc_state[0]:
            self._tc_event = None
        elif tc_state != self._tc_state:
            earliest = max(now, self.topology.next_tc_time)
            deadline = earliest + self._rng.uniform(0, self.config.tt_jitter)
            if self._tc_event is None or deadline < self._tc_event.value:
                self._tc_event = self._schedule_timer(deadline, self._publish_tc)
        self._tc_state = tc_state

        expiry = self.topology.next_expiry
        if expiry is None:
            self._expiry_event = None
        elif self._expiry_event is None or self._expiry_event.value != expiry:
            self._expiry_event = self._schedule_timer(expiry, self._expire_topology)

    def _expire_topology(self, event: Event) -> None:
        if event is not self._expiry_event:
            return
        self._expiry_event = None
        self.topology.expire(self.now)
        self._refresh_timers()

    def _publish_hello(self, interface: ProtocolInterface, periodic: bool, event: Event) -> None:
        if interface.hello_event is not event:
            return
        now = self.now
        hello = self.topology.prepare_hello(interface.network.name, now=now, periodic=periodic)
        interface.last_hello = now
        self._transmit(interface, [hello], now)
        interval = self.config.hello_parameters.hello_interval - interface.rng.uniform(0, self.config.hp_jitter)
        interface.hello_event = self._schedule_timer(now + interval, partial(self._publish_hello, interface, True))
        self._refresh_timers()

    def _publish_tc(self, event: Event) -> None:
        if event is not self._tc_event:
            return
        now = self.now
        tc = self.topology.prepare_tc(now=now)
        if tc is not None:
            self.topology.record_tc_generated(tc, now=now)
            for interface in self.interfaces.values():
                self._transmit(interface, [tc], now)
        interval = self.config.tc_parameters.interval - self._rng.uniform(0, self.config.tp_jitter)
        self._tc_event = self._schedule_timer(now + interval, self._publish_tc)
        self._refresh_timers()

    def _transmit(
        self,
        interface: ProtocolInterface,
        messages: Sequence[ManetMessage],
        target_time: float,
    ) -> None:
        network = interface.network
        earliest = max(target_time, self.manager.time + self.manager.lookahead)
        start = max(earliest, interface.tx_available)
        latest = earliest + self.config.max_send_delay
        # Locally generated messages are sent individually. Only forwarded TCs are batched.
        hello = isinstance(messages[0], HelloMessage)
        own_tc = isinstance(messages[0], TCMessage) and messages[0].originator == self.topology.originator
        if hello:
            start = max(start, interface.last_hello_tx + self.config.hello_parameters.hello_min_interval)
        if own_tc:
            start = max(start, interface.last_tc_tx + self.config.tc_parameters.min_interval)

        payloads = encode_frames(
            messages, mtu=network.mtu, source_ip=interface.source_ip,
            source_mac=network.mac, config=self.config,
        )
        for payload in payloads:
            if start > latest:
                self._drop('radio_busy')
                break
            duration = self.manager.transmit_duration(network.txid, payload)
            if duration is None:
                return
            self.manager.schedule_frame(
                ScheduledFrame(start_time=start, txid=network.txid, payload=payload, duration=duration)
            )
            if hello:
                interface.last_hello_tx = start
            if own_tc:
                interface.last_tc_tx = start
            start += duration
            interface.tx_available = start

    def _drop(self, reason: str, detail: str | Exception = '') -> None:
        logger.debug('[olsrv2] DROP owner=%d reason=%s detail=%s', self.manager.owner, reason, detail)
