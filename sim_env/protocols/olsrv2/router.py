"""OLSRv2 control-plane core: TC flooding, topology lifetime and routing."""
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from math import inf, isfinite
from types import MappingProxyType

from .information import LinkStatus, is_routable
from .neighborhood import OLSRv2Neighborhood, _metric
from .routing import calculate_routes
from .tc import TCAddress, build_tc, read_tc
from .topology import Topology
from .wire import ManetMessage, decode_time, encode_time


@dataclass(frozen=True, slots=True)
class TCParameters:
    interval: float = 5.0
    min_interval: float = 1.25
    hold_time: float = 15.0
    advertisement_hold_time: float = 15.0
    received_hold_time: float = 30.0
    processed_hold_time: float = 30.0
    forwarded_hold_time: float = 30.0
    hop_limit: int = 255

    def __post_init__(self):
        times = (self.interval, self.hold_time, self.received_hold_time,
                 self.processed_hold_time, self.forwarded_hold_time)
        if any(not isfinite(t) or t <= 0 for t in times):
            raise ValueError('TC intervals must be finite and positive')
        if (not isfinite(self.min_interval) or
                not 0 <= self.min_interval <= self.interval <= self.hold_time):
            raise ValueError('require TC_MIN_INTERVAL <= TC_INTERVAL <= T_HOLD_TIME')
        if not isfinite(self.advertisement_hold_time) or self.advertisement_hold_time < 0:
            raise ValueError('A_HOLD_TIME must be finite and nonnegative')
        if not isinstance(self.hop_limit, int) or not 1 <= self.hop_limit <= 255:
            raise ValueError('TC hop limit must be in 1..255')
        if any(decode_time(encode_time(t)) != t for t in (self.interval, self.hold_time)):
            raise ValueError('advertised TC times must be representable')


@dataclass(frozen=True, slots=True)
class TCReception:
    """Forward is a detached message to enqueue once on every listed interface."""
    accepted: bool = False
    processed: bool = False
    forward: ManetMessage | None = None
    interfaces: tuple = ()


class OLSRv2Router(OLSRv2Neighborhood):
    """Single-metric control plane; the caller transports returned messages.

    Returning a forwarding action commits duplicate suppression. The caller
    must enqueue that action as a unit; this core does not model radio retries.
    """

    def __init__(self, *, tc_parameters=None, **kwargs):
        super().__init__(**kwargs)
        self.tc_parameters = tc_parameters if tc_parameters is not None else TCParameters()
        if not isinstance(self.tc_parameters, TCParameters):
            raise ValueError('expected TCParameters')
        self._topology = Topology()
        self._received = {}
        self._processed = {}
        self._forwarded = {}
        self._attached = {}
        self._advertised = ()
        self._ansn = 0
        self._message_sequence = 0
        self._last_tc = -inf
        self._last_nonempty_tc = -inf
        self._routes = ()
        self._route_input = None

    @property
    def ansn(self):
        return self._ansn

    @property
    def advertised_addresses(self):
        return self._advertised

    @property
    def attached_networks(self):
        return tuple(self._attached.values())

    @property
    def router_topology(self):
        return self._topology.routers

    @property
    def routable_topology(self):
        return self._topology.routable

    @property
    def attached_topology(self):
        return self._topology.attached

    @property
    def advertising_routers(self):
        return self._topology.advertising

    @property
    def routes(self):
        return self._routes

    @property
    def processed_messages(self):
        return MappingProxyType(self._processed)

    @property
    def forwarded_messages(self):
        return MappingProxyType(self._forwarded)

    @property
    def received_messages(self):
        return MappingProxyType({key: MappingProxyType(value) for key, value in self._received.items()})

    @property
    def next_expiry(self):
        times = [super().next_expiry, self._topology.next_expiry]
        times.extend(self._processed.values())
        times.extend(self._forwarded.values())
        times.extend(t for values in self._received.values() for t in values.values())
        times.append(self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time)
        return min((t for t in times if t is not None and t > self._now), default=None)

    @property
    def tc_required(self):
        return bool(self._links) and (bool(self._advertised) or
            self._now < self._last_nonempty_tc + self.tc_parameters.advertisement_hold_time)

    @property
    def next_tc_time(self):
        if not self.tc_required:
            return None
        return max(self._now, self._last_tc + self.tc_parameters.interval)

    def lookup_route(self, destination):
        address = ip_address(destination)
        if address.version != self.address_family:
            raise ValueError('destination address family differs from instance')
        if any(address in prefix for prefix in self._owned_addresses(self._now)):
            return None
        matches = [route for route in self._routes if address in route.destination]
        route = max(matches, key=lambda r: r.destination.prefixlen, default=None)
        if route is not None and any(address in prefix and route.destination.prefixlen <= prefix.prefixlen
                                     for prefix in self._attached):
            return None
        return route

    def _check_local_overlap(self, addresses, manet, except_id=None):
        super()._check_local_overlap(addresses, manet, except_id)
        if any(prefix.subnet_of(address) for prefix in self._attached for address in addresses):
            raise ValueError('interface address contains a locally attached network')

    def _read_hello(self, message, source_address, now):
        hello = super()._read_hello(message, source_address, now)
        identities = hello.addresses
        if hello.originator is not None:
            identities = identities | {ip_network(hello.originator)}
        if any(prefix.subnet_of(address) for prefix in self._attached for address in identities):
            raise ValueError('HELLO identity contains a locally attached network')
        return hello

    def set_attached_network(self, address, *, metric, hops=1, now):
        address = self._address(address)
        cost = _metric(metric)
        self._check_time(now)
        if not isinstance(hops, int) or not 0 <= hops <= 255:
            raise ValueError('gateway distance must be in 0..255')
        if not is_routable(address) or self.originator == address.network_address and address.prefixlen == address.max_prefixlen:
            raise ValueError('invalid attached network')
        interfaces = self._owned_addresses(now) | {a for n in self._neighbors for a in n.addresses}
        if any(address.subnet_of(local) for local in interfaces):
            raise ValueError('attached network is contained in a known interface address')
        if any(ip_network(n.originator) == address for n in self._neighbors if n.originator is not None):
            raise ValueError('attached network equals a neighbor originator')
        self.expire(now)
        self._attached[address] = TCAddress(address, metric=cost, gateway_hops=hops)
        self._reconcile(now)

    def remove_attached_network(self, address, *, now):
        address = self._address(address)
        if address not in self._attached:
            raise ValueError('attached network not configured')
        self.expire(now)
        del self._attached[address]
        self._reconcile(now)

    def remove_address(self, interface_id, address, *, now):
        super().remove_address(interface_id, address, now=now)
        self._reconcile(now)

    def expire(self, now):
        super().expire(now)
        # NHDP removes expired local-address records after _reconcile().
        # Their removal may make a remote destination eligible again.
        self._refresh_routes(now)

    def _sync_advertised(self):
        addresses = {}
        for neighbor in self._neighbors:
            if (not neighbor.symmetric or not neighbor.routing_mpr_selector
                    or neighbor.originator is None or neighbor.out_metric is None):
                continue
            originator = ip_network(neighbor.originator)
            addresses[originator] = TCAddress(originator, roles=1, metric=neighbor.out_metric)
            for address in neighbor.addresses:
                if is_routable(address):
                    roles = 3 if address == originator else 2
                    addresses[address] = TCAddress(address, roles=roles, metric=neighbor.out_metric)
        addresses.update(self._attached)
        advertised = tuple(sorted(addresses.values(), key=lambda item: (int(item.address.network_address), item.address.prefixlen)))
        if advertised != self._advertised:
            self._advertised = advertised
            self._ansn = (self._ansn + 1) & 0xffff

    def _reconcile(self, now, *, lost_links=()):
        # Attached prefixes may contain MANET identities; only equality or
        # a remote super-prefix constitutes ownership (RFC 7181 section 12.2).
        self._lost = {a: end for a, end in self._lost.items()
                      if not any(prefix.subnet_of(a) for prefix in self._attached)}
        for key, values in self._two_hop.items():
            self._two_hop[key] = [t for t in values
                                  if not any(prefix.subnet_of(t.address) for prefix in self._attached)]
        super()._reconcile(now, lost_links=lost_links)
        self._topology.expire(now)
        self._topology.purge_owned(self._owned_addresses(now), local_attached=self._attached)
        self._processed = {key: time for key, time in self._processed.items() if time > now}
        self._forwarded = {key: time for key, time in self._forwarded.items() if time > now}
        self._received = {key: {signature: time for signature, time in values.items() if time > now}
                          for key, values in self._received.items() if key in self._links}
        self._sync_advertised()
        self._refresh_routes(now)

    def _refresh_routes(self, now):
        two_hop = tuple(t for values in self._two_hop.values() for t in values)
        inputs = (
            frozenset((key, iface.addresses, iface.manet) for key, iface in self._interfaces.items()),
            frozenset((key, l.neighbor_addresses, l.status(now), l.out_metric)
                      for key, values in self._links.items() for l in values),
            frozenset((n.addresses, n.originator, n.symmetric, n.will_routing) for n in self._neighbors),
            frozenset((t.neighbor_addresses, t.address, t.out_metric) for t in two_hop if t.expires > now),
            self._topology.snapshot, frozenset(self._owned_addresses(now)), frozenset(self._attached),
        )
        if inputs != self._route_input:
            self._routes = calculate_routes(interfaces=self._interfaces, links=self._links,
                neighbors=self._neighbors, two_hop=two_hop, routers=self._topology.routers,
                routable=self._topology.routable, attached=self._topology.attached,
                owned=self._owned_addresses(now), local_attached=self._attached, now=now)
            self._route_input = inputs

    def build_tc(self, *, now):
        """Build one complete TC for all interfaces, or None when not eligible.

        Minimum interval is enforced. Periodic calls and jitter remain the
        caller's responsibility; next_tc_time indicates the periodic deadline.
        """
        self.expire(now)
        if not self.tc_required or now < self._last_tc + self.tc_parameters.min_interval:
            return None
        message = build_tc(originator=self.originator, seq_num=self._message_sequence,
            ansn=self.ansn, addresses=self._advertised, validity=self.tc_parameters.hold_time,
            interval=self.tc_parameters.interval, hop_limit=self.tc_parameters.hop_limit,
            metric_type=self.metric_type)
        self._message_sequence = (self._message_sequence + 1) & 0xffff
        self._last_tc = now
        if self._advertised:
            self._last_nonempty_tc = now
        return message

    def receive_tc(self, message, *, interface_id, source_address, now):
        """Validate before mutation; process once and independently consider flooding."""
        self._manet_interface(interface_id)
        self._check_time(now)
        source = ip_address(source_address)
        if source.version != self.address_family:
            raise ValueError('source address family differs from instance')
        try:
            received = read_tc(message, address_family=self.address_family,
                               metric_type=self.metric_type, owned=self._owned_addresses(now),
                               local_attached=self._attached)
            if not isfinite(now + received.validity):
                raise ValueError('TC validity exceeds clock range')
        except ValueError:
            return TCReception()
        if received.originator == self.originator:
            return TCReception()
        self.expire(now)
        links = [l for l in self._links[interface_id] if l.status(now) == LinkStatus.SYMMETRIC
                 and any(source in address for address in l.neighbor_addresses)]
        if not links:
            return TCReception()
        signature = (message.message_type, received.originator, received.seq_num)
        processed = signature not in self._processed
        if processed:
            self._processed[signature] = now + self.tc_parameters.processed_hold_time
            self._topology.apply(received, now=now, owned=self._owned_addresses(now),
                                 local_attached=self._attached)
            self._refresh_routes(now)
        forward, interfaces = None, ()
        if (message.hop_limit is not None and message.hop_limit > 1
                and (message.hop_count is None or message.hop_count < 255)):
            seen = self._received.setdefault(interface_id, {})
            if signature not in seen:
                seen[signature] = now + self.tc_parameters.received_hold_time
                if signature not in self._forwarded and any(l.flooding_mpr_selector for l in links):
                    self._forwarded[signature] = now + self.tc_parameters.forwarded_hold_time
                    forward = message.copy()
                    forward.hop_limit -= 1
                    if forward.hop_count is not None:
                        forward.hop_count += 1
                    interfaces = tuple(self._links)
        return TCReception(True, processed, forward, interfaces)
