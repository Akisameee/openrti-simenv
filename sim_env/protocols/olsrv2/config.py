"""NHDP, TC and IPv4 control-plane deployment parameters."""
from dataclasses import dataclass, fields
from functools import cached_property
from ipaddress import IPv4Address
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from scapy.utils import in4_getnsmac

from .message import TimeCodeField


@dataclass(frozen=True, slots=True)
class InterfaceParameters:
    """RFC 6130 section 15 defaults, without optional link-quality filtering."""
    hello_interval: float = 2.0
    hello_min_interval: float = 0.5
    refresh_interval: float = 2.0
    h_hold_time: float = 6.0
    l_hold_time: float = 6.0

    def __post_init__(self):
        if any(
            not isfinite(getattr(self, field.name)) or getattr(self, field.name) < 0
            for field in fields(self)
        ):
            raise ValueError('NHDP intervals must be finite and nonnegative')
        if not 0 < self.hello_interval <= self.refresh_interval <= self.h_hold_time:
            raise ValueError('require 0 < HELLO_INTERVAL <= REFRESH_INTERVAL <= H_HOLD_TIME')
        if self.hello_min_interval > self.hello_interval:
            raise ValueError('HELLO_MIN_INTERVAL exceeds HELLO_INTERVAL')
        for value in (self.hello_interval, self.h_hold_time):
            if not TimeCodeField.is_representable(value):
                raise ValueError('advertised NHDP times must be representable under RFC 5497')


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
        times = (
            self.interval,
            self.hold_time,
            self.received_hold_time,
            self.processed_hold_time,
            self.forwarded_hold_time
        )
        if any(not isfinite(t) or t <= 0 for t in times):
            raise ValueError('TC intervals must be finite and positive')
        if (
            not isfinite(self.min_interval)
            or not 0 <= self.min_interval <= self.interval <= self.hold_time
        ):
            raise ValueError('require TC_MIN_INTERVAL <= TC_INTERVAL <= T_HOLD_TIME')
        if not isfinite(self.advertisement_hold_time) or self.advertisement_hold_time < 0:
            raise ValueError('A_HOLD_TIME must be finite and nonnegative')
        if not isinstance(self.hop_limit, int) or not 1 <= self.hop_limit <= 255:
            raise ValueError('TC hop limit must be in 1..255')
        if not all(TimeCodeField.is_representable(t) for t in (self.interval, self.hold_time)):
            raise ValueError('advertised TC times must be representable')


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

    @cached_property
    def control_mac(self) -> str:
        return in4_getnsmac(self.control_ip.packed)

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
