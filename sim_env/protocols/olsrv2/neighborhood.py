"""OLSRv2 HELLO extensions and MPR state, sharing NHDP's information bases."""
from dataclasses import dataclass, field, replace
from ipaddress import ip_address, ip_network
from math import inf

from .information import (
    IPAddress, LinkStatus, OLSRv2LinkTuple, OLSRv2NeighborTuple, OLSRv2TwoHopTuple,
)
from .mpr import flooding_graph, routing_graph, select_mprs
from .nhdp import NHDP, AddressTLV, _Hello, _overlap
from .wire import (
    TLV, OLSRMessageTLV, OLSRAddressTLV, MetricKind,
    MPRWillingValue, MPRValue, LinkMetricValue, encode_metric, decode_metric,
)


@dataclass
class _OLSRHello(_Hello):
    originator: IPAddress | None = None
    willingness: tuple[int, int] | None = None
    metrics: dict = field(default_factory=dict)
    mprs: dict = field(default_factory=dict)
    incoming_metric: int | None = None
    included: frozenset = frozenset()


def _metric(value):
    return decode_metric(encode_metric(value))


def _willingness(value):
    if not isinstance(value, int) or not 0 <= value <= 15:
        raise ValueError('willingness must be in 0..15')
    return value


class OLSRv2Neighborhood(NHDP):
    """Single-metric OLSRv2 neighborhood; no transport, TC or routing table."""
    _link_type = OLSRv2LinkTuple
    _neighbor_type = OLSRv2NeighborTuple
    _two_hop_type = OLSRv2TwoHopTuple

    def __init__(self, *, originator, address_family=4, metric_type=0,
                 default_in_metric=1, will_flooding=7, will_routing=7,
                 n_hold_time=6.0, i_hold_time=6.0):
        super().__init__(address_family=address_family, n_hold_time=n_hold_time,
                         i_hold_time=i_hold_time)
        self._originator = ip_address(originator)
        if self._originator.version != address_family:
            raise ValueError('originator address family differs from instance')
        if not isinstance(metric_type, int) or not 0 <= metric_type <= 255:
            raise ValueError('metric type must be in 0..255')
        self._metric_type = metric_type
        self._default_in_metric = _metric(default_in_metric)
        self._will_flooding = _willingness(will_flooding)
        self._will_routing = _willingness(will_routing)
        self._flooding_inputs = {}
        self._flooding_selection = {}
        self._routing_input = None
        self._routing_selection = frozenset()

    @property
    def originator(self):
        return self._originator

    @property
    def metric_type(self):
        return self._metric_type

    @property
    def will_flooding(self):
        return self._will_flooding

    @property
    def will_routing(self):
        return self._will_routing

    def _owned_addresses(self, now):
        return super()._owned_addresses(now) | {ip_network(self.originator)}

    def _added_address(self, address, now):
        stale = [n for n in self._neighbors if n.originator is not None and n.originator in address]
        removed = frozenset(a for n in stale for a in n.addresses)
        for key, links in self._links.items():
            self._links[key] = [link for link in links if not link.neighbor_addresses & removed]
        super()._added_address(address, now)
        self._reconcile(now)

    def set_willingness(self, *, flooding, routing, now):
        flooding, routing = _willingness(flooding), _willingness(routing)
        self.expire(now)
        self._will_flooding, self._will_routing = flooding, routing

    def set_incoming_metric(self, interface_id, neighbor_address, value, *, now):
        self._manet_interface(interface_id)
        self._check_time(now)
        value = _metric(value)
        address = self._address(neighbor_address)
        matches = [link for link in self._links[interface_id]
                   if address in link.neighbor_addresses and link.expires > now]
        if len(matches) != 1:
            raise ValueError('incoming metric requires one existing link')
        self.expire(now)
        self._links[interface_id] = [replace(link, in_metric=value)
                                    if address in link.neighbor_addresses else link
                                    for link in self._links[interface_id]]
        self._reconcile(now)

    def flooding_mprs(self, interface_id=None):
        if interface_id is None:
            selected = frozenset(s for values in self._flooding_selection.values() for s in values)
        else:
            self._manet_interface(interface_id)
            selected = self._flooding_selection.get(interface_id, frozenset())
        return frozenset(n.originator for n in self._neighbors if n.originator is not None
                         and any(s <= n.addresses for s in selected))

    def routing_mprs(self):
        return frozenset(n.originator for n in self._neighbors
                         if n.originator is not None and n.addresses in self._routing_selection)

    def _read_hello(self, message, source_address, now):
        base = super()._read_hello(message, source_address, now)
        willingness = [tlv for tlv in message.tlv_block.tlvs
                       if tlv.type == OLSRMessageTLV.MPR_WILLING and (tlv.type_ext or 0) == 0]
        if len(willingness) > 1:
            raise ValueError('duplicate MPR_WILLING')
        local = [a for a, values in base.attributes.items() if AddressTLV.LOCAL_IF in values]
        originator = None
        if message.originator is not None:
            originator = ip_address(message.originator)
        elif not local:
            originator = ip_address(source_address)
        elif len(local) == 1 and local[0].prefixlen == local[0].max_prefixlen:
            originator = local[0].network_address
        if originator is not None:
            if _overlap([ip_network(originator)], self._owned_addresses(now)):
                raise ValueError('remote originator overlaps local ownership')
            if any(originator in address and (AddressTLV.LINK_STATUS in values
                                              or AddressTLV.OTHER_NEIGHB in values)
                   for address, values in base.attributes.items()):
                raise ValueError('neighbor status overlaps message originator')
        result = _OLSRHello(base.validity, base.sending, base.addresses, base.attributes,
                            originator=originator)
        if willingness:
            value = MPRWillingValue.from_value(willingness[0].value)
            result.willingness = value.flooding, value.routing
        for block in message.address_blocks:
            addresses = [self._address((ip_address(raw), prefix))
                         for raw, prefix in zip(block.addresses, block.prefix_lengths)]
            result.included |= frozenset(addresses)
            for tlv in block.tlv_block.tlvs:
                is_metric = tlv.type == OLSRAddressTLV.LINK_METRIC and (tlv.type_ext or 0) == self.metric_type
                is_mpr = tlv.type == OLSRAddressTLV.MPR and (tlv.type_ext or 0) == 0
                if not (is_metric or is_mpr):
                    continue
                for index, raw in tlv.iter_values(len(addresses)):
                    address = addresses[index]
                    if is_metric:
                        # Only associations processed by NHDP have protocol meaning.
                        if address not in base.attributes:
                            continue
                        value = LinkMetricValue.from_value(raw)
                        metrics = result.metrics.setdefault(address, {})
                        for kind in MetricKind:
                            if value.kinds & kind:
                                if kind in metrics and metrics[kind] != value.metric:
                                    raise ValueError('conflicting directional metrics')
                                metrics[kind] = value.metric
                    else:
                        value = MPRValue.from_value(raw)
                        flags = int(value.flooding) | (int(value.routing) << 1)
                        if flags and base.attributes.get(address, {}).get(AddressTLV.LINK_STATUS) != LinkStatus.SYMMETRIC:
                            raise ValueError('MPR requires symmetric link association')
                        result.mprs[address] = result.mprs.get(address, 0) | flags
        return result

    def receive_hello(self, message, *, interface_id, source_address, now, incoming_metric=None):
        self._manet_interface(interface_id)
        self._check_time(now)
        metric = None if incoming_metric is None else _metric(incoming_metric)
        try:
            hello = self._read_hello(message, source_address, now)
            # RFC 7181 §15.3.1 includes different addresses on this receiving interface.
            for kind in MetricKind:
                values = {metrics[kind] for address, metrics in hello.metrics.items()
                          if address in self._interfaces[interface_id].addresses and kind in metrics}
                if len(values) > 1:
                    raise ValueError('conflicting metrics for receiving interface')
        except ValueError:
            return False
        hello.incoming_metric = metric
        self.expire(now)
        self._apply_hello(hello, interface_id, now)
        return True

    def _apply_hello(self, hello, interface_id, now):
        # RFC 7181 §15.3.2: retire a stale, disjoint identity using this originator.
        if hello.willingness is not None and hello.originator is not None:
            stale = [n for n in self._neighbors if n.originator == hello.originator
                     and not _overlap(n.addresses, hello.addresses)]
            if stale:
                removed = frozenset(a for n in stale for a in n.addresses)
                for key, links in self._links.items():
                    self._links[key] = [l for l in links if not l.neighbor_addresses & removed]
                self._reconcile(now)
        super()._apply_hello(hello, interface_id, now)

    def _update_hello_link(self, link, neighbor, hello, interface_id, now):
        link = replace(link, in_metric=(hello.incoming_metric if hello.incoming_metric is not None
                                       else link.in_metric if link.in_metric is not None
                                       else self._default_in_metric))
        if hello.willingness is not None and hello.originator is not None:
            local = self._interfaces[interface_id].addresses
            included = local & hello.included
            if included and link.status(now) == LinkStatus.SYMMETRIC:
                metrics = [hello.metrics.get(a, {}).get(MetricKind.IN_LINK) for a in included
                           if hello.attributes.get(a, {}).get(AddressTLV.LINK_STATUS)
                           in (LinkStatus.HEARD, LinkStatus.SYMMETRIC)]
                link = replace(link, out_metric=next((m for m in metrics if m is not None), None))
            relevant = self._local_addresses_for_mpr()
            flags = 0
            for address in relevant:
                flags |= hello.mprs.get(address, 0)
            advertised = any(hello.attributes.get(a, {}).get(AddressTLV.LINK_STATUS) == LinkStatus.SYMMETRIC
                             for a in relevant)
            link = replace(link, flooding_mpr_selector=(True if flags & 1 else
                           False if advertised else link.flooding_mpr_selector))
            neighbor = replace(neighbor, originator=hello.originator,
                               will_flooding=hello.willingness[0], will_routing=hello.willingness[1],
                               routing_mpr_selector=(True if flags & 2 else
                               False if advertised else neighbor.routing_mpr_selector))
        # Enforce §17.2 before NHDP retires associations or accepts new 2-hop data.
        if link.out_metric is None and link.status(now) == LinkStatus.SYMMETRIC:
            link = replace(link, symmetric_until=-inf)
        return link, neighbor

    def _local_addresses_for_mpr(self):
        return frozenset(a for iface in self._interfaces.values() if iface.manet for a in iface.addresses)

    def _update_hello_two_hop(self, item, hello):
        if hello.willingness is not None and hello.originator is not None:
            metrics = hello.metrics.get(item.address, {})
            return replace(item, in_metric=metrics.get(MetricKind.IN_NEIGHBOR),
                           out_metric=metrics.get(MetricKind.OUT_NEIGHBOR))
        return item

    def _reconcile(self, now, *, lost_links=()):
        for key, links in self._links.items():
            self._links[key] = [replace(l, flooding_mpr_selector=False)
                                if l.status(now) != LinkStatus.SYMMETRIC else l for l in links]
        super()._reconcile(now, lost_links=lost_links)
        links = [l for values in self._links.values() for l in values
                 if l.status(now) == LinkStatus.SYMMETRIC]
        neighbors = []
        for neighbor in self._neighbors:
            matching = [l for l in links if l.neighbor_addresses <= neighbor.addresses]
            incoming = min((l.in_metric for l in matching if l.in_metric is not None), default=None)
            outgoing = min((l.out_metric for l in matching if l.out_metric is not None), default=None)
            neighbor = replace(neighbor, in_metric=incoming, out_metric=outgoing,
                               routing_mpr_selector=neighbor.routing_mpr_selector and neighbor.symmetric)
            if neighbor.originator is None:
                neighbor = replace(neighbor, will_flooding=0, will_routing=0, routing_mpr_selector=False)
            neighbors.append(neighbor)
        self._neighbors = neighbors
        self._refresh_mprs(now)

    def _refresh_mprs(self, now):
        for key in set(self._flooding_inputs) - self._links.keys():
            del self._flooding_inputs[key]
            del self._flooding_selection[key]
        for key, links in self._links.items():
            graph = flooding_graph(links, self._neighbors, self._two_hop[key], now)
            if graph != self._flooding_inputs.get(key):
                self._flooding_inputs[key] = graph
                self._flooding_selection[key] = select_mprs(graph)
        graph = routing_graph(self._neighbors, [t for values in self._two_hop.values() for t in values], now)
        if graph != self._routing_input:
            self._routing_input = graph
            self._routing_selection = select_mprs(graph)
        flooding = [s for values in self._flooding_selection.values() for s in values]
        self._neighbors = [replace(n, flooding_mpr=any(s <= n.addresses for s in flooding),
                                   routing_mpr=n.addresses in self._routing_selection) for n in self._neighbors]

    def build_hello(self, interface_id, *, now, periodic=True):
        message = super().build_hello(interface_id, now=now, periodic=periodic)
        self._refresh_mprs(now)
        message.flags |= 8
        message.originator = self.originator.packed
        message.tlv_block.tlvs.append(TLV(type=OLSRMessageTLV.MPR_WILLING,
            value=bytes(MPRWillingValue(flooding=self.will_flooding, routing=self.will_routing))))
        for block in message.address_blocks:
            for index, (raw, prefix) in enumerate(zip(block.addresses, block.prefix_lengths)):
                address = self._address((ip_address(raw), prefix))
                metrics = {}
                for link in self._links[interface_id]:
                    if address not in link.neighbor_addresses:
                        continue
                    status = link.status(now)
                    if status in (LinkStatus.HEARD, LinkStatus.SYMMETRIC) and link.in_metric is not None:
                        metrics[MetricKind.IN_LINK] = link.in_metric
                    if status == LinkStatus.SYMMETRIC and link.out_metric is not None:
                        metrics[MetricKind.OUT_LINK] = link.out_metric
                neighbor = next((n for n in self._neighbors if address in n.addresses and n.symmetric), None)
                if neighbor is not None:
                    if neighbor.in_metric is not None:
                        metrics[MetricKind.IN_NEIGHBOR] = neighbor.in_metric
                    if neighbor.out_metric is not None:
                        metrics[MetricKind.OUT_NEIGHBOR] = neighbor.out_metric
                    symmetric_link = any(address in l.neighbor_addresses and l.status(now) == LinkStatus.SYMMETRIC
                                         for l in self._links[interface_id])
                    if symmetric_link and (neighbor.flooding_mpr or neighbor.routing_mpr):
                        block.tlv_block.tlvs.append(TLV(type=OLSRAddressTLV.MPR, index_start=index,
                            value=bytes(MPRValue(flooding=int(neighbor.flooding_mpr), routing=int(neighbor.routing_mpr)))))
                # Coalesce directions with equal values, as allowed by RFC 7181 §13.3.2.
                combined = {}
                for kind, value in metrics.items():
                    combined[value] = combined.get(value, 0) | kind
                for value, kinds in sorted(combined.items()):
                    block.tlv_block.tlvs.append(TLV(type=OLSRAddressTLV.LINK_METRIC,
                        type_ext=self.metric_type, index_start=index,
                        value=bytes(LinkMetricValue.from_metric(value, kinds))))
        message.validate()
        return message
