"""Remote OLSRv2 topology updates and expiration (RFC 7181 sections 16–17)."""
from ipaddress import ip_network

from .information import (
    AdvertisingRouter, TopologyTuple, AttachedNetworkTuple, seq_newer,
    _overlaps, _fully_owned,
)


class Topology:
    def __init__(self):
        self._advertising = {}
        self._routers = {}
        self._routable = {}
        self._attached = {}

    @property
    def advertising(self):
        return tuple(self._advertising.values())

    @property
    def routers(self):
        return tuple(self._routers.values())

    @property
    def routable(self):
        return tuple(self._routable.values())

    @property
    def attached(self):
        return tuple(self._attached.values())

    @property
    def snapshot(self):
        return tuple(frozenset((item.originator, item.destination, item.metric,
                               getattr(item, 'hops', None)) for item in group.values())
                     for group in (self._routers, self._routable, self._attached))

    @property
    def next_expiry(self):
        return min((item.expires for group in (self._advertising, self._routers,
                    self._routable, self._attached) for item in group.values()), default=None)

    def apply(self, parsed, *, now, owned, local_attached=()):
        if parsed.ansn is None:
            return False
        previous = self._advertising.get(parsed.originator)
        if previous and parsed.ansn != previous.seq_num and not seq_newer(parsed.ansn, previous.seq_num):
            return False
        end = now + parsed.validity
        self._advertising[parsed.originator] = AdvertisingRouter(parsed.originator, parsed.ansn, end)
        owned = tuple(owned)
        local_attached = tuple(local_attached)
        for item in parsed.addresses:
            for group, enabled, destination in (
                (self._routers, item.roles & 1 and not _overlaps(item.address, owned, local_attached), item.address.network_address),
                (self._routable, item.roles & 2 and not _overlaps(item.address, owned, local_attached), item.address),
                (self._attached, item.gateway_hops is not None and not _fully_owned(item.address, owned, local_attached), item.address),
            ):
                if not enabled:
                    continue
                key = parsed.originator, destination
                if item.metric is None:
                    group.pop(key, None)
                else:
                    args = (parsed.originator, destination, item.metric, parsed.ansn, end)
                    group[key] = (AttachedNetworkTuple(*args, item.gateway_hops) if group is self._attached
                                  else TopologyTuple(*args))
        if parsed.complete:
            for group in (self._routers, self._routable, self._attached):
                for key, item in tuple(group.items()):
                    if item.originator == parsed.originator and seq_newer(parsed.ansn, item.seq_num):
                        del group[key]
        return True

    def expire(self, now):
        for key, item in tuple(self._advertising.items()):
            if item.expires <= now:
                del self._advertising[key]
        for group in (self._routers, self._routable, self._attached):
            for key, item in tuple(group.items()):
                if item.expires <= now or item.originator not in self._advertising:
                    del group[key]

    def purge_owned(self, owned, *, local_attached=()):
        owned = tuple(owned)
        local_attached = tuple(local_attached)
        for key in tuple(self._advertising):
            if _overlaps(ip_network(key), owned, local_attached):
                del self._advertising[key]
        for group in (self._routers, self._routable, self._attached):
            for key, item in tuple(group.items()):
                network = ip_network(item.destination)
                local = (_fully_owned(network, owned, local_attached) if group is self._attached
                         else _overlaps(network, owned, local_attached))
                if local or item.originator not in self._advertising:
                    del group[key]
