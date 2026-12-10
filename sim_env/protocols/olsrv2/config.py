"""Static IPv4 control-plane deployment configuration."""
from ipaddress import IPv4Address
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import InterfaceParameters
from .topology import TCParameters


def _usable(address: IPv4Address) -> IPv4Address:
    if (
        address.is_unspecified
        or address.is_multicast
        or address.is_loopback
        or address.is_reserved
        or int(address) == 0xffffffff
    ):
        raise ValueError('OLSRv2 requires usable IPv4 unicast addresses')
    return address


class OLSRv2Config(BaseModel):
    control_ip: IPv4Address = IPv4Address('224.0.0.109')
    control_port: Literal[269] = 269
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
    def validate_parameters(self) -> 'OLSRv2Config':
        if not self.control_ip.is_multicast:
            raise ValueError('OLSRv2 control_ip must be an IPv4 multicast address')
        hello, tc = self.hello_parameters, self.tc_parameters
        if self.hp_jitter > min(hello.hello_interval / 4, hello.hello_min_interval):
            raise ValueError('HP jitter exceeds HELLO interval/4 or minimum interval')
        if self.ht_jitter > hello.hello_min_interval:
            raise ValueError('HT jitter exceeds HELLO minimum interval')
        if self.tp_jitter > min(tc.interval / 4, tc.min_interval):
            raise ValueError('TP jitter exceeds TC interval/4 or minimum interval')
        if self.tt_jitter > tc.min_interval:
            raise ValueError('TT jitter exceeds TC minimum interval')
        return self
