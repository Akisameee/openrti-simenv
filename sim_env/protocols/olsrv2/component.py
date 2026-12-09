"""Scheduler and radio binding for the OLSRv2 control plane."""
from collections import Counter
from ipaddress import IPv4Address
import logging
from math import inf
from random import Random

from scapy.utils import mac2str

from ...common import ProtocolType
from ..common import ProtocolComponent, ScheduledFrame
from .codec import OLSRv2Codec
from .common import TCReception
from .config import _usable
from .message import (
    CONTROL_IP,
    CONTROL_MAC,
    CONTROL_PORT,
    ControlFrame,
    HelloMessage,
    ManetPacket,
    TCMessage,
)
from .router import OLSRv2Router
from .topology import Topology


logger = logging.getLogger(__name__)


class OLSRv2ProtocolComponent(ProtocolComponent):
    """HELLO/TC transport; application traffic is not implemented."""

    def __init__(self, protocol_type, context):
        if protocol_type != ProtocolType.OLSRv2:
            raise ValueError('OLSRv2ProtocolComponent requires ProtocolType.OLSRv2')
        super().__init__(protocol_type, context)
        self.config = context.unit.data.olsrv2
        if self.config is None or not context.unit.data.network_interfaces:
            raise ValueError('OLSRv2 requires local protocol parameters and interfaces')
        self.interfaces = {
            interface.name: interface
            for interface in context.unit.data.network_interfaces
        }
        self._source_addresses = {
            name: IPv4Address(interface.source_address)
            for name, interface in self.interfaces.items()
        }
        config = self.config
        self.topology = Topology(
            originator=config.originator,
            metric_type=config.metric_type,
            default_in_metric=config.default_in_metric,
            will_flooding=config.will_flooding,
            will_routing=config.will_routing,
            n_hold_time=config.n_hold_time,
            i_hold_time=config.i_hold_time,
            tc_parameters=config.tc_parameters,
        )
        self._codec = OLSRv2Codec(address_family=self.topology.address_family, metric_type=self.topology.metric_type)
        for name, interface in self.interfaces.items():
            self.topology.add_interface(
                name,
                [str(a) for a in interface.addresses],
                parameters=config.hello_parameters,
                now=self.now
            )
        self.router = OLSRv2Router(self.topology)
        self._rx_interfaces = {i.rxid: name for name, i in self.interfaces.items()}
        self._rng = {
            name: Random(f'{config.random_seed}:{context.owner}:{name}')
            for name in (*self.interfaces, None)
        }
        self.started = False
        self.counters = Counter()
        self._events = {}
        self._pending = []
        self._tx_available = {}
        self._last_hello = dict.fromkeys(self.interfaces, -inf)
        self._last_hello_tx = dict.fromkeys(self.interfaces, -inf)
        self._last_tc_tx = dict.fromkeys(self.interfaces, -inf)
        self._last_tc = -inf
        self._hello_state = None
        self._route_state = ()
        self._ansn = self.topology.ansn
        self._tc_required = False

    @property
    def now(self):
        return self.context.clock.monotonic_time

    def validate(self):
        interfaces = self.interfaces.values()
        if (
            self.txids != {i.txid for i in interfaces}
            or self.rxids != {i.rxid for i in interfaces}
        ):
            raise ValueError('OLSRv2 interfaces must exactly cover the component radios')

    def start(self):
        if self.started or not self.context.unit.alive:
            return
        self.validate()
        self.topology.expire(self.now)
        self.started = True
        self._hello_state = self._hello_signature()
        for name in self.interfaces:
            earliest = max(self.now, self._last_hello[name] + self.config.hello_parameters.hello_min_interval)
            self._schedule(
                ('hello', name),
                earliest + self._rng[name].uniform(0, self.config.hp_jitter),
                lambda name=name: self._publish_hello(name)
            )
        self._observe()
        logger.info('[olsrv2] START owner=%d originator=%s', self.context.owner, self.topology.originator)

    def reset(self):
        self.started = False
        for _, handle in self._events.values():
            self.context.cancel(handle)
        self._events.clear()
        self._pending.clear()
        logger.info('[olsrv2] STOP owner=%d counters=%s', self.context.owner, dict(self.counters))

    def encode(self, message):
        raise NotImplementedError('OLSRv2 application traffic is not implemented')

    def _schedule(self, key, deadline, callback, *, earlier_only=True, priority=0):
        previous = self._events.get(key)
        if previous is not None:
            if previous[0] == deadline or earlier_only and previous[0] < deadline:
                return
            self.context.cancel(previous[1])

        def invoke():
            self._events.pop(key, None)
            if self.started:
                callback()

        # ProtocolClock monotonic time currently shares the RTI epoch and rate.
        handle = self.context.call_at(deadline, invoke, priority=priority)
        self._events[key] = deadline, handle

    def _cancel(self, key):
        event = self._events.pop(key, None)
        if event is not None:
            self.context.cancel(event[1])

    def _hello_signature(self):
        # Exclude refreshed deadlines: an unchanged HELLO is not a trigger.
        return (
            frozenset(
                (
                    name,
                    frozenset(
                        (l.neighbor_addresses, l.status(self.now), l.in_metric, l.out_metric)
                        for l in self.topology.links(name)
                    )
                )
                for name in self.interfaces
            ),
            frozenset(
                (
                    n.addresses,
                    n.symmetric,
                    n.in_metric,
                    n.out_metric,
                    n.flooding_mpr,
                    n.routing_mpr
                )
                for n in self.topology.neighbors
            ),
            frozenset(self.topology.lost_neighbors),
        )

    def _observe(self):
        signature = self._hello_signature()
        if signature != self._hello_state:
            self._hello_state = signature
            logger.info(
                '[olsrv2] NEIGHBOR owner=%d symmetric=%s flooding_mprs=%s routing_mprs=%s',
                self.context.owner,
                sorted(str(n.originator) for n in self.topology.neighbors if n.symmetric),
                sorted(map(str, self.topology.flooding_mprs())),
                sorted(map(str, self.topology.routing_mprs()))
            )
            for name in self.interfaces:
                deadline = max(self.now, self._last_hello[name] + self.config.hello_parameters.hello_min_interval)
                deadline += self._rng[name].uniform(0, self.config.ht_jitter)
                self._schedule(('hello', name), deadline, lambda name=name: self._publish_hello(name))
        routes = self.router.routes
        if routes != self._route_state:
            old = {r.destination: r for r in self._route_state}
            new = {r.destination: r for r in routes}
            logger.info(
                '[olsrv2] ROUTE owner=%d changed=%s removed=%s',
                self.context.owner,
                [
                    (str(r.destination), str(r.next_hop), r.interface_id, r.metric)
                    for dest, r in new.items()
                    if old.get(dest) != r
                ],
                sorted(map(str, old.keys() - new.keys()))
            )
            self._route_state = routes
        required = self.topology.tc_required
        if not required:
            self._cancel(('tc',))
        elif (
            self.topology.ansn != self._ansn
            or not self._tc_required
            or ('tc',) not in self._events
        ):
            deadline = max(self.now, self._last_tc + self.config.tc_parameters.min_interval)
            deadline += self._rng[None].uniform(0, self.config.tt_jitter)
            self._schedule(('tc',), deadline, self._publish_tc)
        self._ansn, self._tc_required = self.topology.ansn, required
        deadline = self.topology.next_expiry
        if deadline is None:
            self._cancel(('expire',))
        else:
            self._schedule(('expire',), deadline, self._expire, earlier_only=False)

    def _expire(self):
        self.topology.expire(self.now)
        self._observe()

    def _publish_hello(self, name):
        hello = self.topology.prepare_hello(name, now=self.now)
        self._last_hello[name] = self.now
        self._queue_control([hello], (name,), self.now)
        interval = self.config.hello_parameters.hello_interval
        deadline = self.now + interval - self._rng[name].uniform(0, self.config.hp_jitter)
        self._schedule(('hello', name), deadline, lambda: self._publish_hello(name))
        self._observe()

    def _publish_tc(self):
        tc = self.topology.prepare_tc(now=self.now)
        if tc is not None:
            tc.validate()
            self.topology.record_tc_generated(tc, now=self.now)
            self._last_tc = self.now
            self._queue_control([tc], tuple(self.interfaces), self.now)
        if self.topology.tc_required:
            deadline = max(self.now, self._last_tc) + self.config.tc_parameters.interval
            deadline -= self._rng[None].uniform(0, self.config.tp_jitter)
            self._schedule(('tc',), deadline, self._publish_tc)
        self._observe()

    def _validate_control_channel(self, frame: ControlFrame, interface_id: str) -> IPv4Address:
        ip, udp = frame.ip, frame.udp
        if frame.dst != CONTROL_MAC or ip.dst != CONTROL_IP or ip.ttl != 1:
            raise ValueError('unexpected control destination or TTL')
        if udp.sport != CONTROL_PORT or udp.dport != CONTROL_PORT:
            raise ValueError('unexpected control UDP port')
        mtu = self.interfaces[interface_id].mtu
        if not isinstance(mtu, int) or not 68 <= mtu <= 65535:
            raise ValueError('invalid IPv4 MTU')
        if ip.len > mtu:
            raise ValueError('control frame exceeds receiving interface MTU')
        mac = mac2str(frame.src)
        if mac[0] & 1 or not any(mac):
            raise ValueError('invalid control source MAC')
        return _usable(IPv4Address(ip.src))

    def receive(self, frame):
        if not self.started:
            return
        interface_id = self._rx_interfaces.get(frame.receive_rxid)
        if interface_id is None:
            self._drop('unknown_receiver')
            return
        try:
            control_frame = self._codec.decode_frame(frame.payload, copy=False)
            self._codec.validate_frame(control_frame)
            source = self._validate_control_channel(control_frame, interface_id)
        except ValueError as error:
            self._drop('invalid_frame', error)
            return
        if frame.receive_time < self.context.time:
            logger.debug(
                '[olsrv2] LATE owner=%d seconds=%.9f',
                self.context.owner, self.context.time - frame.receive_time
            )
        messages = control_frame.messages
        forwards = []
        self.counters['rx_frames'] += 1
        for message in messages:
            if message.message_type == 0:
                accepted = isinstance(message, HelloMessage) and self.topology.receive_hello(
                    message,
                    interface_id=interface_id,
                    source_address=source,
                    now=self.now,
                )
                self.counters['rx_hello' if accepted else 'invalid_hello'] += 1
                logger.debug(
                    '[olsrv2] HELLO owner=%d source=%s accepted=%s',
                    self.context.owner, source, accepted
                )
            elif message.message_type == 1:
                result = (
                    self.topology.receive_tc(message, interface_id=interface_id, source_address=source, now=self.now)
                    if isinstance(message, TCMessage) else TCReception()
                )
                self.counters['rx_tc' if result.accepted else 'rejected_tc'] += 1
                if result.accepted and not result.processed:
                    self.counters['duplicate_tc'] += 1
                if result.interfaces:
                    forwarded = self._codec.update_message(message, **dict(result.forward_fields))
                    forwards.append((forwarded, result.interfaces))
                logger.debug(
                    '[olsrv2] TC owner=%d source=%s originator=%s seq=%s accepted=%s processed=%s forward=%s',
                    self.context.owner, source,
                    message.originator, message.seq_num,
                    result.accepted, result.processed, bool(result.interfaces)
                )
            else:
                self.counters['unknown_message'] += 1
        if forwards:
            deadline = self.now + self._rng[None].uniform(0, self.config.forward_jitter)
            by_interfaces = {}
            for message, interfaces in forwards:
                by_interfaces.setdefault(interfaces, []).append(message)
            for interfaces, messages in by_interfaces.items():
                self._queue_control(messages, interfaces, deadline)
            self.counters['forward_tc'] += len(forwards)
        self._observe()
        logger.debug(
            '[olsrv2] RX owner=%d interface=%s source=%s messages=%d',
            self.context.owner,
            interface_id,
            source,
            len(messages)
        )

    def _queue_control(self, messages, interfaces, deadline):
        # Bound pending jitter work; each received packet is already MTU bounded.
        if len(self._pending) >= 64:
            self._drop('pending_limit')
            return
        self._pending.append((deadline, interfaces, messages))
        self._schedule(('flush',), deadline, self._flush, priority=10)

    def _flush(self):
        groups = {}
        pending = []
        for deadline, interfaces, messages in self._pending:
            if deadline > self.now:
                pending.append((deadline, interfaces, messages))
            elif self.now - deadline > self.config.max_send_delay:
                self._drop('late_control')
            else:
                for name in interfaces:
                    group = groups.setdefault(name, [deadline, []])
                    group[0] = min(group[0], deadline)
                    group[1].extend(messages)
        self._pending = pending
        for name, (deadline, messages) in groups.items():
            self._transmit(name, messages, deadline)
        if pending:
            self._schedule(('flush',), min(item[0] for item in pending), self._flush, priority=10)

    def _control_frames(self, name, messages) -> list[ControlFrame]:
        interface = self.interfaces[name]
        mtu = interface.mtu
        if not isinstance(mtu, int) or not 68 <= mtu <= 65535:
            raise ValueError('invalid IPv4 MTU')
        source_ip = _usable(self._source_addresses[name])
        try:
            mac = bytes.fromhex(interface.mac.replace(':', ''))
        except (ValueError, AttributeError) as error:
            raise ValueError('invalid source MAC') from error
        if len(mac) != 6 or mac[0] & 1 or not any(mac):
            raise ValueError('invalid source MAC')
        source_mac = ':'.join(f'{octet:02x}' for octet in mac)

        groups = []
        pending = []
        header_size = ManetPacket().wire_size
        max_size = mtu - 28  # IPv4 without options and UDP headers.
        size = header_size
        for message in messages:
            message_size = message.wire_size
            if header_size + message_size > max_size:
                raise ValueError('control message exceeds IPv4 MTU')
            if pending and size + message_size > max_size:
                groups.append(pending)
                pending = []
                size = header_size
            pending.append(message)
            size += message_size
        if pending:
            groups.append(pending)

        return [
            ControlFrame.from_packet(
                ManetPacket(messages=group),
                source_ip=source_ip,
                source_mac=source_mac,
            )
            for group in groups
        ]

    def _transmit(self, name, messages, deadline):
        interface = self.interfaces[name]
        try:
            frames = self._control_frames(name, messages)
            payloads = [self._codec.encode_frame(frame) for frame in frames]
        except ValueError as error:
            self._drop('encode_control', error)
            return
        earliest = self.context.time + self.context.lookahead
        start = max(earliest, self._tx_available.get(interface.txid, earliest))
        for frame, payload in zip(frames, payloads):
            contained = frame.messages
            hello = any(m.message_type == 0 for m in contained)
            own_tc = any(m.message_type == 1 and m.originator == self.topology.originator for m in contained)
            if hello:
                start = max(start, self._last_hello_tx[name] + self.config.hello_parameters.hello_min_interval)
            if own_tc:
                start = max(start, self._last_tc_tx[name] + self.config.tc_parameters.min_interval)
            if start - (deadline + self.context.lookahead) > self.config.max_send_delay:
                self._drop('radio_busy')
                break
            duration = self.context.transmit_duration(interface.txid, payload)
            self.context.schedule_frame(
                ScheduledFrame(
                    start_time=start,
                    txid=interface.txid,
                    payload=payload,
                    duration=duration
                )
            )
            if hello:
                self._last_hello_tx[name] = start
            if own_tc:
                self._last_tc_tx[name] = start
            self.counters['tx_frames'] += 1
            self.counters['tx_hello'] += sum(m.message_type == 0 for m in contained)
            self.counters['tx_tc'] += sum(m.message_type == 1 for m in contained)
            logger.debug(
                '[olsrv2] TX owner=%d interface=%s start=%.9f bytes=%d',
                self.context.owner,
                name,
                start,
                len(payload)
            )
            start += duration
            self._tx_available[interface.txid] = start

    def _drop(self, reason, detail=''):
        self.counters[f'drop_{reason}'] += 1
        log = logger.error if reason == 'encode_control' else logger.debug
        log('[olsrv2] DROP owner=%d reason=%s detail=%s', self.context.owner, reason, detail)
