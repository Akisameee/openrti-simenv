"""Run the OLSRv2 control plane on the local scheduler and radios."""
from collections import Counter
from functools import cached_property
from ipaddress import IPv4Address
import logging
from math import inf
from random import Random
from struct import error as StructError
from typing import TYPE_CHECKING, ClassVar, Iterator

from scapy.layers.inet import IP, UDP
from scapy.utils import in4_getnsmac, mac2str, str2mac
from simpy.events import Event, Process

from ...common import ProtocolType
from ...messages import Message
from ..common import ProtocolComponent, ReceivedFrame, ScheduledFrame
from .codec import OLSRv2Codec
from .config import _usable
from .message import (
    ControlFrame,
    HelloMessage,
    ManetMessage,
    ManetPacket,
    TCMessage,
)
from .router import OLSRv2Router
from .topology import Topology

if TYPE_CHECKING:
    from ..manager import ProtocolManager


logger = logging.getLogger(__name__)


class OLSRv2Protocol(ProtocolComponent):
    protocol_type: ClassVar[ProtocolType] = ProtocolType.OLSRv2

    def __init__(self, manager: "ProtocolManager") -> None:
        super().__init__(manager)
        data = manager.unit.data
        config = manager.unit.team_config.olsrv2_config
        if config is None or not data.network_interfaces:
            raise ValueError('OLSRv2 requires team protocol parameters and local interfaces')
        self.config = config
        self.control_ip = config.control_ip
        self.control_port = config.control_port
        self.interfaces = {interface.name: interface for interface in data.network_interfaces}
        self._rx_interfaces = {interface.rxid: name for name, interface in self.interfaces.items()}
        self._sources: dict[str, tuple[IPv4Address, str]] = {}

        for name, interface in self.interfaces.items():
            if not 68 <= interface.mtu <= 65535:
                raise ValueError(f'invalid IPv4 MTU on {name}')
            mac = bytes.fromhex(interface.mac.replace(':', ''))
            if len(mac) != 6 or mac[0] & 1 or not any(mac):
                raise ValueError(f'invalid source MAC on {name}')
            source = _usable(IPv4Address(interface.source_address))
            self._sources[name] = source, str2mac(mac)

        self.topology = Topology(
            originator=min(source for source, _ in self._sources.values()),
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
                interface.addresses,
                parameters=config.hello_parameters,
                now=self.now,
            )
        self.router = OLSRv2Router(self.topology)

        self._rng = {
            name: Random(f'{config.random_seed}:{manager.owner}:{name}')
            for name in (*self.interfaces, None)
        }
        self.started = False
        self.counters = Counter()
        self._tx_available: dict[int, float] = {}
        self._last_hello = dict.fromkeys(self.interfaces, -inf)
        self._last_hello_tx = dict.fromkeys(self.interfaces, -inf)
        self._last_tc_tx = dict.fromkeys(self.interfaces, -inf)
        self._last_tc = -inf
        self._hello_state = None
        self._tc_state = False, self.topology.ansn
        self._hello_times: dict[str, float] = {}
        self._tc_time = inf
        self._timer_process: Process | None = None
        self._timer_changed: Event | None = None
        self._waiting_until = inf

    @property
    def now(self) -> float:
        return self.manager.clock.monotonic_time

    @cached_property
    def control_mac(self) -> str:
        return in4_getnsmac(self.control_ip.packed)

    def validate(self) -> None:
        if (
            self.txids != {interface.txid for interface in self.interfaces.values()}
            or self.rxids != self._rx_interfaces.keys()
        ):
            raise ValueError('OLSRv2 interfaces must exactly cover the protocol radios')

    def start(self) -> None:
        if self.started or not self.manager.unit.alive:
            return
        self.validate()
        now = self.now
        self.topology.expire(now)
        self.started = True
        self._hello_state = self._hello_signature(now)
        for name in self.interfaces:
            self._schedule_hello(name, now, self.config.hp_jitter)
        self._refresh_timers()
        self._timer_process = self.manager.env.process(self._timer_loop())
        logger.info('[olsrv2] START owner=%d originator=%s', self.manager.owner, self.topology.originator)

    def reset(self) -> None:
        self.started = False
        self._timer_process = None
        if self._timer_changed is not None and not self._timer_changed.triggered:
            self._timer_changed.succeed()
        self._timer_changed = None
        self._hello_times.clear()
        self._tc_time = inf
        self._tc_state = False, self.topology.ansn
        logger.info('[olsrv2] STOP owner=%d counters=%s', self.manager.owner, dict(self.counters))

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
            control_frame = OLSRv2Codec.decode_frame(frame.payload)
            OLSRv2Codec.validate_frame(control_frame)
            source = self._receive_source(control_frame, interface)
        except ValueError as error:
            self._drop('invalid_frame', error)
            return

        now = self.now
        self.counters['rx_frames'] += 1
        forwards: dict[str, list[ManetMessage]] = {}
        for message in control_frame[ManetPacket].messages:
            if isinstance(message, HelloMessage):
                self.receive_hello(message, interface, source, now)
            elif isinstance(message, TCMessage):
                self.receive_tc(message, interface, source, now, forwards)
            else:
                self.counters['unknown_message'] += 1

        if forwards:
            target_time = now + self._rng[None].uniform(0, self.config.forward_jitter)
            for name, messages in forwards.items():
                self._transmit(name, messages, target_time)
        self._refresh_timers()

    def receive_hello(
        self,
        message: HelloMessage,
        interface: str,
        source: IPv4Address,
        now: float,
    ) -> None:
        accepted = self.topology.receive_hello(
            message,
            interface_id=interface,
            source_address=source,
            now=now,
        )
        self.counters['rx_hello' if accepted else 'invalid_hello'] += 1

    def receive_tc(
        self,
        message: TCMessage,
        interface: str,
        source: IPv4Address,
        now: float,
        forwards: dict[str, list[ManetMessage]],
    ) -> None:
        result = self.topology.receive_tc(
            message,
            interface_id=interface,
            source_address=source,
            now=now,
        )
        self.counters['rx_tc' if result.accepted else 'rejected_tc'] += 1
        if result.accepted and not result.processed:
            self.counters['duplicate_tc'] += 1
        if result.interfaces:
            forwarded = message.copy()
            for field, value in result.forward_fields:
                forwarded.setfieldval(field, value)
            for name in result.interfaces:
                forwards.setdefault(name, []).append(forwarded)
            self.counters['forward_tc'] += 1

    def _receive_source(self, frame: ControlFrame, interface: str) -> IPv4Address:
        ip, udp = frame[IP], frame[UDP]
        if (
            ip.dst != str(self.control_ip)
            or frame.dst != self.control_mac
            or ip.ttl != 1
        ):
            raise ValueError('unexpected control destination or TTL')
        if udp.sport != self.control_port or udp.dport != self.control_port:
            raise ValueError('unexpected control UDP port')
        if ip.len > self.interfaces[interface].mtu:
            raise ValueError('control frame exceeds receiving interface MTU')
        mac = mac2str(frame.src)
        if mac[0] & 1 or not any(mac):
            raise ValueError('invalid control source MAC')
        return _usable(IPv4Address(ip.src))

    def _schedule_hello(self, name: str, now: float, jitter: float) -> None:
        earliest = max(now, self._last_hello[name] + self.config.hello_parameters.hello_min_interval)
        self._hello_times[name] = earliest + self._rng[name].uniform(0, jitter)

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
        return links, neighbors, frozenset(self.topology.lost_neighbors)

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
            for name in self.interfaces:
                self._schedule_hello(name, now, self.config.ht_jitter)

        tc_state = self.topology.tc_required, self.topology.ansn
        if not tc_state[0]:
            self._tc_time = inf
        elif tc_state != self._tc_state:
            earliest = max(now, self._last_tc + self.config.tc_parameters.min_interval)
            self._tc_time = earliest + self._rng[None].uniform(0, self.config.tt_jitter)
        self._tc_state = tc_state

        changed = self._timer_changed
        if changed is not None and not changed.triggered:
            deadline = min(min(self._hello_times.values(), default=inf), self._tc_time, self._expiry_time())
            if deadline != self._waiting_until:
                changed.succeed()

    def _expiry_time(self) -> float:
        expiry = self.topology.next_expiry
        return inf if expiry is None else expiry

    def _timer_loop(self) -> Iterator[Event]:
        env = self.manager.env
        while self._timer_process is env.active_process:
            name = min(self._hello_times, key=self._hello_times.__getitem__)
            hello_time = self._hello_times[name]
            expiry_time = self._expiry_time()
            deadline = min(hello_time, self._tc_time, expiry_time)
            if deadline > env.now:
                self._waiting_until = deadline
                changed = self._timer_changed = env.event()
                yield env.timeout(deadline - env.now) | changed
                if self._timer_changed is changed:
                    self._timer_changed = None
                continue
            if deadline == expiry_time:
                self.topology.expire(self.now)
                self._refresh_timers()
            elif deadline == hello_time:
                del self._hello_times[name]
                self._publish_hello(name)
                if name not in self._hello_times:
                    self._hello_times[name] = (
                        self.now + self.config.hello_parameters.hello_interval
                        - self._rng[name].uniform(0, self.config.hp_jitter)
                    )
            else:
                self._tc_time = inf
                self._publish_tc()
                if self._tc_state[0] and self._tc_time == inf:
                    self._tc_time = (
                        self.now + self.config.tc_parameters.interval
                        - self._rng[None].uniform(0, self.config.tp_jitter)
                    )

    def _publish_hello(self, name: str) -> None:
        now = self.now
        hello = self.topology.prepare_hello(name, now=now)
        self._last_hello[name] = now
        self._transmit(name, [hello], now)
        self._refresh_timers()

    def _publish_tc(self) -> None:
        now = self.now
        tc = self.topology.prepare_tc(now=now)
        if tc is not None:
            self.topology.record_tc_generated(tc, now=now)
            self._last_tc = now
            for name in self.interfaces:
                self._transmit(name, [tc], now)
        self._refresh_timers()

    def _control_frames(self, name: str, messages: list[ManetMessage]) -> list[ControlFrame]:
        capacity = self.interfaces[name].mtu - (20 + 8 + 1)  # IPv4, UDP and MANET headers.
        groups: list[list[ManetMessage]] = []
        group = []
        size = 0
        for message in messages:
            length = message.size if message.size is not None else len(message)
            if length > capacity:
                raise ValueError('control message exceeds IPv4 MTU')
            if size + length > capacity:
                groups.append(group)
                group = []
                size = 0
            group.append(message)
            size += length
        if group:
            groups.append(group)

        source_ip, source_mac = self._sources[name]
        return [
            ControlFrame.from_packet(
                ManetPacket(messages=group),
                source_ip=source_ip,
                source_mac=source_mac,
                destination_ip=self.control_ip,
                destination_mac=self.control_mac,
                control_port=self.control_port,
            )
            for group in groups
        ]

    def _transmit(self, name: str, messages: list[ManetMessage], target_time: float) -> None:
        try:
            frames = self._control_frames(name, messages)
            payloads = [OLSRv2Codec.encode_frame(frame) for frame in frames]
        except (ValueError, StructError) as error:
            self._drop('encode_control', error)
            return

        txid = self.interfaces[name].txid
        earliest = max(target_time, self.manager.time + self.manager.lookahead)
        start = max(earliest, self._tx_available.get(txid, -inf))
        latest = earliest + self.config.max_send_delay
        originator = self.topology.originator.packed
        for frame, payload in zip(frames, payloads):
            contained = frame[ManetPacket].messages
            hello_count = sum(message.message_type == 0 for message in contained)
            tc_count = sum(message.message_type == 1 for message in contained)
            own_tc = any(message.message_type == 1 and message.originator == originator for message in contained)
            if hello_count:
                start = max(start, self._last_hello_tx[name] + self.config.hello_parameters.hello_min_interval)
            if own_tc:
                start = max(start, self._last_tc_tx[name] + self.config.tc_parameters.min_interval)
            if start > latest:
                self._drop('radio_busy')
                break

            duration = self.manager.transmit_duration(txid, payload)
            self.manager.schedule_frame(
                ScheduledFrame(
                    start_time=start,
                    txid=txid,
                    payload=payload,
                    duration=duration,
                )
            )
            if hello_count:
                self._last_hello_tx[name] = start
            if own_tc:
                self._last_tc_tx[name] = start
            self.counters['tx_frames'] += 1
            self.counters['tx_hello'] += hello_count
            self.counters['tx_tc'] += tc_count
            start += duration
            self._tx_available[txid] = start

    def _drop(self, reason: str, detail: str | Exception = '') -> None:
        self.counters[f'drop_{reason}'] += 1
        log = logger.error if reason == 'encode_control' else logger.debug
        log('[olsrv2] DROP owner=%d reason=%s detail=%s', self.manager.owner, reason, detail)
