"""Static IPv4 control-plane deployment configuration."""
from ipaddress import IPv4Address
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .information import InterfaceParameters
from .router import TCParameters


def _usable(address: IPv4Address) -> IPv4Address:
    if (address.is_unspecified or address.is_multicast or address.is_loopback
            or address.is_reserved or int(address) == 0xffffffff):
        raise ValueError('OLSRv2 requires usable IPv4 unicast addresses')
    return address


class OLSRv2InterfaceConfig(BaseModel):
    txid: int = Field(ge=0, strict=True)
    rxid: int = Field(ge=0, strict=True)
    addresses: list[IPv4Address] = Field(min_length=1)
    source_address: IPv4Address
    mac: str
    model_config = ConfigDict(extra='forbid')

    @field_validator('mac')
    @classmethod
    def validate_mac(cls, value: str) -> str:
        if not re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', value):
            raise ValueError('MAC must contain six colon-separated octets')
        octets = bytes.fromhex(value.replace(':', ''))
        if octets[0] & 1 or not any(octets):
            raise ValueError('MAC must be a nonzero unicast address')
        return value.lower()

    @model_validator(mode='after')
    def validate_addresses(self) -> 'OLSRv2InterfaceConfig':
        for address in self.addresses:
            _usable(address)
        if len(set(self.addresses)) != len(self.addresses):
            raise ValueError('interface addresses must be unique')
        if self.source_address not in self.addresses:
            raise ValueError('source_address must belong to its interface')
        return self


class OLSRv2NodeConfig(BaseModel):
    originator: IPv4Address
    interfaces: dict[str, OLSRv2InterfaceConfig] = Field(min_length=1)
    metric_type: int = Field(0, ge=0, le=255, strict=True)
    default_in_metric: int = Field(1, ge=1, le=16776960, strict=True)
    will_flooding: int = Field(7, ge=0, le=15, strict=True)
    will_routing: int = Field(7, ge=0, le=15, strict=True)
    n_hold_time: float = Field(6.0, ge=0, allow_inf_nan=False)
    i_hold_time: float = Field(6.0, ge=0, allow_inf_nan=False)
    hello_parameters: InterfaceParameters = Field(default_factory=InterfaceParameters)
    tc_parameters: TCParameters = Field(default_factory=TCParameters)
    hp_jitter: float = Field(.5, ge=0, allow_inf_nan=False)
    ht_jitter: float = Field(.5, ge=0, allow_inf_nan=False)
    tp_jitter: float = Field(.5, ge=0, allow_inf_nan=False)
    tt_jitter: float = Field(.5, ge=0, allow_inf_nan=False)
    forward_jitter: float = Field(.5, ge=0, allow_inf_nan=False)
    random_seed: int = Field(0, strict=True)
    max_send_delay: float = Field(.5, ge=0, allow_inf_nan=False)
    model_config = ConfigDict(extra='forbid')

    @model_validator(mode='after')
    def validate_node(self) -> 'OLSRv2NodeConfig':
        _usable(self.originator)
        hello, tc = self.hello_parameters, self.tc_parameters
        if self.hp_jitter > min(hello.hello_interval / 4, hello.hello_min_interval):
            raise ValueError('HP jitter exceeds HELLO interval/4 or minimum interval')
        if self.ht_jitter > hello.hello_min_interval:
            raise ValueError('HT jitter exceeds HELLO minimum interval')
        if self.tp_jitter > min(tc.interval / 4, tc.min_interval):
            raise ValueError('TP jitter exceeds TC interval/4 or minimum interval')
        if self.tt_jitter > tc.min_interval:
            raise ValueError('TT jitter exceeds TC minimum interval')
        txids, rxids, addresses, macs = set(), set(), set(), set()
        for name, interface in self.interfaces.items():
            if not name:
                raise ValueError('interface ID must not be empty')
            if (interface.txid in txids or interface.rxid in rxids
                    or addresses.intersection(interface.addresses) or interface.mac in macs):
                raise ValueError('interfaces require distinct radios, addresses and MACs')
            txids.add(interface.txid)
            rxids.add(interface.rxid)
            addresses.update(interface.addresses)
            macs.add(interface.mac)
        return self


class OLSRv2NetworkConfig(BaseModel):
    nodes: dict[int, OLSRv2NodeConfig] = Field(min_length=1)
    mtu: int = Field(1500, ge=68, le=65535, strict=True)
    model_config = ConfigDict(extra='forbid')

    @model_validator(mode='after')
    def validate_ownership(self) -> 'OLSRv2NetworkConfig':
        addresses, macs, txids, rxids = set(), set(), set(), set()
        for uid, node in self.nodes.items():
            if uid < 0:
                raise ValueError('node UID must be nonnegative')
            owned = {node.originator}
            owned.update(address for interface in node.interfaces.values() for address in interface.addresses)
            node_macs = {interface.mac for interface in node.interfaces.values()}
            node_txids = {interface.txid for interface in node.interfaces.values()}
            node_rxids = {interface.rxid for interface in node.interfaces.values()}
            if (addresses.intersection(owned) or macs.intersection(node_macs)
                    or txids.intersection(node_txids) or rxids.intersection(node_rxids)):
                raise ValueError('OLSRv2 nodes require unique addresses, MACs and radio bindings')
            addresses.update(owned)
            macs.update(node_macs)
            txids.update(node_txids)
            rxids.update(node_rxids)
        return self
