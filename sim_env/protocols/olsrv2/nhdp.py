"""NHDP HELLO processing, independent of transport and simulation scheduling.

Callers supply monotonic seconds and the actual IP source and receive interface.
The information bases follow RFC 6130, with RFC 7188 TLV interpretation.
Periodic/triggered transmission and jitter belong to the later runtime binding.
"""
from dataclasses import dataclass, replace
from enum import IntEnum
from ipaddress import ip_address, ip_network
from math import inf, isfinite
from types import MappingProxyType
from typing import Iterable

from scapy.fields import ByteEnumField

from .information import (
    InterfaceId, InterfaceParameters, LinkStatus, LinkTuple, LocalInterface,
    NeighborTuple, NetworkAddress, TwoHopTuple,
)
from .wire import (
    AddressBlock, ManetMessage, TLV, TLVBlock, decode_time_value, encode_time,
)


class AddressTLV(IntEnum):
    LOCAL_IF = 2
    LINK_STATUS = 3
    OTHER_NEIGHB = 4


class LocalIf(IntEnum):
    THIS_IF = 0
    OTHER_IF = 1


class MessageTLV(IntEnum):
    # RFC 5497 section 9.2 / IANA Message TLV registry.
    INTERVAL_TIME = 0
    VALIDITY_TIME = 1


class HelloMessage(ManetMessage):
    """RFC 6130 HELLO (message type 0), using RFC 5444's native fields."""
    name = 'NHDP HELLO'
    fields_desc = [ByteEnumField('message_type', 0, {0: 'HELLO'})] + ManetMessage.fields_desc[1:]


def _overlap(left, right):
    return any(a.overlaps(b) for a in left for b in right)


@dataclass
class _Hello:
    """Validated receive associations; transient, never a second wire format."""
    validity: float
    sending: frozenset[NetworkAddress]
    addresses: frozenset[NetworkAddress]
    attributes: dict


class NHDP:
    """Local, interface and neighbor information bases for one address family.

    Parameters are fixed for an interface's lifetime. Query results are immutable;
    changes enter only through local-interface operations, HELLO, or expiration.
    Link quality is fixed at one (RFC 6130 section 14.1).
    """

    _link_type = LinkTuple
    _neighbor_type = NeighborTuple
    _two_hop_type = TwoHopTuple

    def __init__(self, *, address_family=4, n_hold_time=6.0, i_hold_time=6.0):
        if address_family not in (4, 6):
            raise ValueError('NHDP requires IPv4 or IPv6')
        if any(not isfinite(value) or value < 0 for value in (n_hold_time, i_hold_time)):
            raise ValueError('NHDP hold times must be finite and nonnegative')
        self.address_family = address_family
        self.n_hold_time = n_hold_time
        self.i_hold_time = i_hold_time
        self._now = -inf
        self._interfaces: dict[InterfaceId, LocalInterface] = {}
        self._links: dict[InterfaceId, list[LinkTuple]] = {}
        self._two_hop: dict[InterfaceId, list[TwoHopTuple]] = {}
        self._neighbors: list[NeighborTuple] = []
        self._lost: dict[NetworkAddress, float] = {}
        self._removed: dict[NetworkAddress, float] = {}

    @property
    def interfaces(self):
        return MappingProxyType(self._interfaces)

    @property
    def neighbors(self) -> tuple[NeighborTuple, ...]:
        return tuple(self._neighbors)

    @property
    def lost_neighbors(self):
        return MappingProxyType(self._lost)

    @property
    def removed_addresses(self):
        return MappingProxyType(self._removed)

    def links(self, interface_id: InterfaceId) -> tuple[LinkTuple, ...]:
        return tuple(self._links[interface_id])

    def two_hop(self, interface_id: InterfaceId) -> tuple[TwoHopTuple, ...]:
        return tuple(self._two_hop[interface_id])

    def _address(self, address) -> NetworkAddress:
        value = ip_network(address, strict=False)
        if value.version != self.address_family:
            raise ValueError('address family differs from NHDP instance')
        return value

    def _local_addresses(self):
        return frozenset(addr for iface in self._interfaces.values() for addr in iface.addresses)

    def _owned_addresses(self, now):
        return self._local_addresses() | {addr for addr, end in self._removed.items() if end > now}

    def _check_time(self, now):
        if not isfinite(now) or now < self._now:
            raise ValueError('NHDP time must be finite and monotonic')

    def _manet_interface(self, interface_id):
        interface = self._interfaces[interface_id]
        if not interface.manet:
            raise ValueError('HELLO requires a MANET interface')
        return interface

    def add_interface(self, interface_id: InterfaceId, addresses: Iterable, *, now: float,
                      manet=True, parameters: InterfaceParameters | None = None):
        if interface_id in self._interfaces:
            raise ValueError('interface already exists')
        addresses = frozenset(self._address(addr) for addr in addresses)
        if not addresses:
            raise ValueError('interface needs at least one address')
        parameters = parameters if parameters is not None else InterfaceParameters()
        if not isinstance(parameters, InterfaceParameters):
            raise ValueError('expected InterfaceParameters')
        self._check_local_overlap(addresses, manet)
        self.expire(now)
        self._interfaces[interface_id] = LocalInterface(addresses, manet, parameters)
        if manet:
            self._links[interface_id] = []
            self._two_hop[interface_id] = []
        for address in addresses:
            self._added_address(address, now)

    def _check_local_overlap(self, addresses, manet, except_id=None):
        for interface_id, interface in self._interfaces.items():
            if interface_id == except_id:
                continue
            for address in addresses:
                for existing in interface.addresses:
                    # Shared MANET addresses need an external non-interference
                    # guarantee (RFC 6130 section 6), which this core cannot infer.
                    if address.overlaps(existing) and (
                        address != existing or (manet and interface.manet)
                    ):
                        raise ValueError('overlapping local interface addresses')

    def remove_interface(self, interface_id: InterfaceId, *, now: float):
        interface = self._interfaces[interface_id]
        self.expire(now)
        del self._interfaces[interface_id]
        self._links.pop(interface_id, None)
        self._two_hop.pop(interface_id, None)
        for address in interface.addresses - self._local_addresses():
            if self.i_hold_time:
                self._removed[address] = now + self.i_hold_time
        self._reconcile(now)

    def add_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self._interfaces[interface_id]
        address = self._address(address)
        self._check_local_overlap([address], interface.manet, except_id=interface_id)
        self.expire(now)
        self._interfaces[interface_id] = replace(interface, addresses=interface.addresses | {address})
        self._added_address(address, now)

    def remove_address(self, interface_id: InterfaceId, address, *, now: float):
        interface = self._interfaces[interface_id]
        address = self._address(address)
        if address not in interface.addresses:
            raise ValueError('address not assigned to interface')
        if len(interface.addresses) == 1:
            self.remove_interface(interface_id, now=now)
            return
        self.expire(now)
        self._interfaces[interface_id] = replace(interface, addresses=interface.addresses - {address})
        if address not in self._local_addresses() and self.i_hold_time:
            self._removed[address] = now + self.i_hold_time

    def _added_address(self, address, now):
        # RFC 6130 section 9.3: remove the conflicting remote router, not only
        # the overlapping address, including links on its other interfaces.
        self._removed.pop(address, None)
        matches = [n for n in self._neighbors if _overlap(n.addresses, [address])]
        removed = frozenset(addr for n in matches for addr in n.addresses)
        for interface_id, links in self._links.items():
            self._links[interface_id] = [link for link in links if not (
                link.neighbor_addresses & removed or _overlap(link.neighbor_addresses, [address])
            )]
        self._reconcile(now)
        self._neighbors = [n for n in self._neighbors if n not in matches]
        self._lost = {addr: end for addr, end in self._lost.items() if not addr.overlaps(address)}
        for interface_id, tuples in self._two_hop.items():
            self._two_hop[interface_id] = [t for t in tuples if not t.address.overlaps(address)]

    @property
    def next_expiry(self) -> float | None:
        times = list(self._removed.values()) + list(self._lost.values())
        for links in self._links.values():
            for link in links:
                times.extend((link.symmetric_until, link.heard_until, link.expires))
        times.extend(t.expires for tuples in self._two_hop.values() for t in tuples)
        return min((time for time in times if time > self._now), default=None)

    def expire(self, now: float):
        """Apply deadlines in chronological order, even if the caller jumps ahead."""
        self._check_time(now)
        while (deadline := self.next_expiry) is not None and deadline <= now:
            self._now = deadline
            for interface_id, links in self._links.items():
                self._links[interface_id] = [link for link in links if link.expires > deadline]
            self._reconcile(deadline)
            self._lost = {addr: end for addr, end in self._lost.items() if end > deadline}
            self._removed = {addr: end for addr, end in self._removed.items() if end > deadline}
        self._now = now

    def _reconcile(self, now, *, lost_links=()):
        """Apply all section 13 side effects after a link-set update.

        During HELLO merging, lost_links records (local interface, old source
        addresses, resulting neighbor addresses). A merged Neighbor Tuple starts
        non-symmetric, so its flag alone cannot record a discarded symmetric link.
        """
        lost_sources = {}
        lost_neighbors = set()
        for interface_id, sources, neighbor_addresses in lost_links:
            lost_sources.setdefault(interface_id, set()).update(sources)
            lost_neighbors.add(neighbor_addresses)
        links = [link for values in self._links.values() for link in values]
        neighbors = []
        for neighbor in self._neighbors:
            matching = [link for link in links if link.neighbor_addresses <= neighbor.addresses]
            symmetric = any(link.status(now) == LinkStatus.SYMMETRIC for link in matching)
            if symmetric:
                for address in neighbor.addresses:
                    self._lost.pop(address, None)
            elif (neighbor.symmetric or neighbor.addresses in lost_neighbors) and self.n_hold_time:
                for address in neighbor.addresses:
                    self._lost[address] = now + self.n_hold_time
            if any(link.heard_until > now for link in matching):
                neighbors.append(replace(neighbor, symmetric=symmetric))
        self._neighbors = neighbors
        for interface_id, tuples in self._two_hop.items():
            symmetric_sources = {link.neighbor_addresses for link in self._links[interface_id]
                                 if link.status(now) == LinkStatus.SYMMETRIC}
            removed_sources = lost_sources.get(interface_id, set())
            self._two_hop[interface_id] = [t for t in tuples
                                         if t.expires > now
                                         and t.neighbor_addresses in symmetric_sources
                                         and not t.neighbor_addresses & removed_sources]

    def build_hello(self, interface_id: InterfaceId, *, now: float, periodic=True) -> HelloMessage:
        interface = self._manet_interface(interface_id)
        self.expire(now)
        # Each address has at most one value per NHDP TLV type. All local
        # addresses are included, and this generator advertises all neighbors.
        attributes = {}
        for address in self._local_addresses():
            attributes[address] = {AddressTLV.LOCAL_IF: (
                LocalIf.THIS_IF if address in interface.addresses else LocalIf.OTHER_IF
            )}
        for link in self._links[interface_id]:
            status = link.status(now)
            if status != LinkStatus.PENDING:
                for address in link.neighbor_addresses:
                    attributes.setdefault(address, {})[AddressTLV.LINK_STATUS] = status
        for neighbor in self._neighbors:
            if neighbor.symmetric:
                for address in neighbor.addresses:
                    values = attributes.setdefault(address, {})
                    if values.get(AddressTLV.LINK_STATUS) != LinkStatus.SYMMETRIC:
                        values[AddressTLV.OTHER_NEIGHB] = LinkStatus.SYMMETRIC
        for address in self._lost:
            if address not in attributes:
                attributes[address] = {AddressTLV.OTHER_NEIGHB: LinkStatus.LOST}
        addresses = sorted(attributes, key=lambda addr: (int(addr.network_address), addr.prefixlen))
        blocks = []
        # RFC 5444 limits each block to 255 addresses; splitting blocks does not
        # omit information or introduce a second HELLO transmission.
        for offset in range(0, len(addresses), 255):
            group = addresses[offset:offset + 255]
            tlvs = [TLV(type=int(kind), index_start=index, value=bytes([value]))
                    for index, address in enumerate(group)
                    for kind, value in sorted(attributes[address].items())]
            blocks.append(AddressBlock.from_addresses(
                [addr.network_address.packed for addr in group],
                prefix_lengths=[addr.prefixlen for addr in group], tlvs=tlvs,
            ))
        params = interface.parameters
        times = [TLV(type=MessageTLV.VALIDITY_TIME, value=bytes([encode_time(params.h_hold_time)]))]
        if periodic:
            times.append(TLV(type=MessageTLV.INTERVAL_TIME, value=bytes([encode_time(params.hello_interval)])))
        message = HelloMessage(address_length=3 if self.address_family == 4 else 15,
                               tlv_block=TLVBlock(tlvs=times), address_blocks=blocks)
        message.validate()
        return message

    def _read_hello(self, message, source_address, now):
        """Validate before mutation; return decoded associations, not a second wire model."""
        if not isinstance(message, ManetMessage) or message.message_type != 0:
            raise ValueError('not HELLO')
        message.validate()
        if message.address_size != (4 if self.address_family == 4 else 16):
            raise ValueError('incorrect HELLO address length')
        if message.hop_limit not in (None, 1) or message.hop_count not in (None, 0):
            raise ValueError('HELLO must not be forwarded')
        source = ip_address(source_address)
        if source.version != self.address_family:
            raise ValueError('incorrect source address family')
        times = {kind: [] for kind in MessageTLV}
        for tlv in message.tlv_block.tlvs:
            if (tlv.type_ext or 0) == 0 and tlv.type in times:
                times[tlv.type].append(tlv.value)
        if len(times[MessageTLV.VALIDITY_TIME]) != 1 or len(times[MessageTLV.INTERVAL_TIME]) > 1:
            raise ValueError('HELLO requires one validity and at most one interval TLV')
        hop_count = 255 if message.hop_count is None else message.hop_count + 1
        validity = decode_time_value(times[MessageTLV.VALIDITY_TIME][0], hop_count=hop_count)
        for value in times[MessageTLV.INTERVAL_TIME]:
            decode_time_value(value, hop_count=hop_count)
        if not isfinite(now + validity):
            raise ValueError('HELLO validity exceeds clock range')
        allowed = {AddressTLV.LOCAL_IF: {0, 1}, AddressTLV.LINK_STATUS: {0, 1, 2},
                   AddressTLV.OTHER_NEIGHB: {0, 1}}
        attributes = {}
        for block in message.address_blocks:
            addresses = [self._address((ip_address(address), prefix))
                         for address, prefix in zip(block.addresses, block.prefix_lengths)]
            for tlv in block.tlv_block.tlvs:
                if (tlv.type_ext or 0) != 0 or tlv.type not in allowed:
                    continue
                for index, raw_value in tlv.iter_values(len(addresses)):
                    # RFC 7188 sections 4.2–4.3: truncate excess octets,
                    # zero-extend absent ones, ignore unknown/UNSPECIFIED values.
                    value = raw_value[0] if raw_value else 0
                    if value not in allowed[tlv.type]:
                        continue
                    values = attributes.setdefault(addresses[index], {})
                    if tlv.type in values and values[tlv.type] != value:
                        raise ValueError('conflicting HELLO address attributes')
                    values[tlv.type] = value
        local = self._owned_addresses(now)
        sending = set()
        neighbor = set()
        for address, values in attributes.items():
            if AddressTLV.LOCAL_IF in values:
                if len(values) != 1 or _overlap([address], local):
                    raise ValueError('invalid remote local address')
                neighbor.add(address)
                if values[AddressTLV.LOCAL_IF] == LocalIf.THIS_IF:
                    sending.add(address)
        if not sending:
            sending.add(self._address(source))
            if _overlap(sending, local):
                raise ValueError('source overlaps a local address')
        neighbor.update(sending)
        return _Hello(validity, frozenset(sending), frozenset(neighbor), attributes)

    def receive_hello(self, message: ManetMessage, *, interface_id: InterfaceId,
                      source_address, now: float) -> bool:
        """Process a valid HELLO; malformed messages return False without mutation.

        Wrong local interface or backwards time are caller errors and raise.
        Generic byte decoding belongs at the caller's packet receive boundary.
        """
        self._manet_interface(interface_id)
        self._check_time(now)
        try:
            hello = self._read_hello(message, source_address, now)
        except ValueError:
            return False
        self.expire(now)
        self._apply_hello(hello, interface_id, now)
        return True

    def _update_hello_link(self, link, neighbor, hello, interface_id, now):
        """Allow a protocol extension to update this HELLO's current tuples."""
        return link, neighbor

    def _update_hello_two_hop(self, item, hello):
        return item

    def _apply_hello(self, hello, interface_id, now):
        interface = self._interfaces[interface_id]
        validity, sending, addresses, attributes = (
            hello.validity, hello.sending, hello.addresses, hello.attributes,
        )
        # Sections 12.3–12.4: reconcile identity using advertised address overlap.
        matches = [n for n in self._neighbors if _overlap(n.addresses, addresses)]
        removed = frozenset(addr for n in matches for addr in n.addresses) - addresses
        lost = frozenset(addr for n in matches if n.symmetric for addr in n.addresses) - addresses
        neighbor = (replace(matches[0], addresses=addresses) if len(matches) == 1
                    else self._neighbor_type(addresses))
        self._neighbors = [n for n in self._neighbors if n not in matches] + [neighbor]
        if self.n_hold_time:
            for address in lost:
                self._lost.setdefault(address, now + self.n_hold_time)
        # Sections 12.5–12.6: retire addresses on every local interface before
        # applying this interface's HELLO. Prune associations whose link vanished.
        lost_links = []
        for key, links in self._links.items():
            lost_links.extend((key, link.neighbor_addresses, addresses) for link in links
                              if not link.neighbor_addresses - removed
                              and link.status(now) == LinkStatus.SYMMETRIC)
            self._links[key] = [replace(link, neighbor_addresses=link.neighbor_addresses - removed)
                                for link in links if link.neighbor_addresses - removed]
            self._two_hop[key] = [replace(t, neighbor_addresses=t.neighbor_addresses - removed)
                                  for t in self._two_hop[key] if t.neighbor_addresses - removed]
        links = self._links[interface_id]
        matching = [link for link in links if link.neighbor_addresses & sending]
        self._links[interface_id] = [item for item in links if item not in matching]
        if len(matching) == 1:
            link = matching[0]
            # Keep the source-interface identity of retained partial HELLO data
            # equal to its link's address list (RFC 6130 Appendix B).
            self._two_hop[interface_id] = [
                replace(t, neighbor_addresses=sending)
                if t.neighbor_addresses & link.neighbor_addresses else t
                for t in self._two_hop[interface_id]
                if not (t.neighbor_addresses & link.neighbor_addresses and t.address in addresses)
            ]
        else:
            link = self._link_type(frozenset(), -inf, -inf, now + validity)
            lost_links.extend((interface_id, previous.neighbor_addresses, addresses)
                              for previous in matching if previous.status(now) == LinkStatus.SYMMETRIC)
        reported = {values[AddressTLV.LINK_STATUS]
                    for addr, values in attributes.items()
                    if addr in interface.addresses and AddressTLV.LINK_STATUS in values}
        sym_until, expires = link.symmetric_until, link.expires
        if reported & {LinkStatus.HEARD, LinkStatus.SYMMETRIC}:
            sym_until = now + validity
        elif LinkStatus.LOST in reported and sym_until > now:
            sym_until = -inf
            if link.heard_until > now and not link.pending and not link.lost:
                expires = now + interface.parameters.l_hold_time
        heard_until = max(now + validity, sym_until)
        link = replace(link, neighbor_addresses=sending, heard_until=heard_until,
                       symmetric_until=sym_until, expires=expires)
        if link.status(now) == LinkStatus.PENDING:
            link = replace(link, expires=max(expires, heard_until))
        elif link.status(now) in (LinkStatus.HEARD, LinkStatus.SYMMETRIC):
            link = replace(link, expires=max(expires, heard_until + interface.parameters.l_hold_time))
        link, updated_neighbor = self._update_hello_link(link, neighbor, hello, interface_id, now)
        self._neighbors = [updated_neighbor if item is neighbor else item for item in self._neighbors]
        self._links[interface_id].append(link)
        if (len(matching) == 1 and matching[0].status(now) == LinkStatus.SYMMETRIC
                and link.status(now) != LinkStatus.SYMMETRIC):
            lost_links.append((interface_id, matching[0].neighbor_addresses, addresses))
        # Retire old source associations before accepting new two-hop data.
        # Extension consistency runs below, once all current tuples are updated.
        NHDP._reconcile(self, now, lost_links=lost_links)
        if link.status(now) == LinkStatus.SYMMETRIC:
            local = self._owned_addresses(now)
            tuples = self._two_hop[interface_id]
            for address, values in attributes.items():
                if address in addresses or _overlap([address], local):
                    continue
                link_status = values.get(AddressTLV.LINK_STATUS)
                other_status = values.get(AddressTLV.OTHER_NEIGHB)
                symmetric = link_status == LinkStatus.SYMMETRIC or other_status == LinkStatus.SYMMETRIC
                withdrawn = link_status in (LinkStatus.LOST, LinkStatus.HEARD) or other_status == LinkStatus.LOST
                if symmetric or withdrawn:
                    previous = next((t for t in tuples if t.address == address
                                     and t.neighbor_addresses & sending), None)
                    tuples[:] = [t for t in tuples if not (
                        t.address == address and t.neighbor_addresses & sending
                    )]
                    if symmetric:
                        item = (replace(previous, neighbor_addresses=sending, expires=now + validity)
                                if previous is not None else self._two_hop_type(sending, address, now + validity))
                        tuples.append(self._update_hello_two_hop(item, hello))
        self._reconcile(now)
