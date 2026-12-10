from ipaddress import IPv4Address
import re

from pydantic import BaseModel, model_validator, ConfigDict, Field
import json
import logging
from functools import cached_property
from pathlib import Path
from typing import *

from sim_env.common import *
from sim_env.units import *
from sim_env.mobility import *
from sim_env.radios import *
from sim_env.radios import FrequencyBand, FrequencyRange
from sim_env.protocols.tdma import FixedTDMASchedule
from sim_env.protocols.link16.config import Link16NetworkConfig
from sim_env.protocols.olsrv2.config import OLSRv2Config

FREQ_RANGES = [
    FrequencyRange(
        name="BASE_HF", freq_min=2e6, freq_max=29.9999e6,
        protocol_type=ProtocolType.Base, split_interval=1e5, n_split=64
    ),
    FrequencyRange(
        name="BASE_UHF_LOW", freq_min=225e6, freq_max=399.975e6,
        protocol_type=ProtocolType.Base, split_interval=1e6, n_split=64
    ),
    FrequencyRange(
        name="BASE_UHF_HIGH", freq_min=960e6, freq_max=1215e6,
        protocol_type=ProtocolType.Base, split_interval=3e6, n_split=64
    ),
]

NETWORKING_FREQ_BANDS = {
    Team.Red: FrequencyBand.from_midpoint(29_700_000, 100_000),
    Team.Blue: FrequencyBand.from_midpoint(29_850_000, 100_000),
}

class TeamConfig(BaseModel):
    link16: Link16NetworkConfig | None = Field(None, description="Link16 固定网络资源计划")
    olsrv2_config: OLSRv2Config | None = Field(None, description="本队 OLSRv2 协议参数")
    tdma: Dict[ProtocolType, FixedTDMASchedule] = Field(
        default_factory=dict, description="各协议的固定 TDMA 时间表，未配置时不启用"
    )
    link_update_interval: float = Field(10.0, description="链路更新间隔")
    heartbeat_interval: float = Field(5.0, gt=0, allow_inf_nan=False, description="心跳间隔")
    networking_freq_band: FrequencyBand = Field(
        default_factory=lambda: NETWORKING_FREQ_BANDS[Team.Red].model_copy(),
        description="组网系统工作频段"
    )
    freq_ranges: List[FrequencyRange] = Field(default_factory=lambda: [
        freq_range.model_copy() for freq_range in FREQ_RANGES
    ], description="可用频率范围")

    active_recon_range: float = Field(3000.0, description="主动侦察范围")
    active_recon_width: float = Field(2.0 * np.pi, description="侦察宽度")
    active_recon_interval: float = Field(5.0, description="侦察间隔")

    strike_range: float = Field(2000.0, description="攻击范围")
    strike_range_width: float = Field(1.5 * np.pi, description="攻击范围宽度")
    strike_interval: float = Field(3.0, description="攻击间隔")

    jamming_duration: float = Field(10.0, description="干扰时长")

    task_assign_interval: float = Field(20.0, description="任务分配间隔")

    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

    @model_validator(mode="after")
    def validate_olsrv2_tdma(self) -> "TeamConfig":
        if ProtocolType.OLSRv2 in self.tdma:
            raise ValueError('OLSRv2 does not support a generic TDMA schedule')
        return self

    @model_validator(mode="before")
    @classmethod
    def migrate_networking_freq(cls, data: Any) -> Any:
        if isinstance(data, dict) and "networking_freq_band" not in data and "networking_freq" in data:
            data = dict(data)
            data["networking_freq_band"] = FrequencyBand.from_midpoint(
                data.pop("networking_freq"),
                1e5,
            )
        return data

    @cached_property
    def networking_freq(self) -> int:
        return int(self.networking_freq_band.midpoint)

class SimulationConfig(BaseModel):
    n_mobility_federate: int = Field(1, description="移动联邦数量")
    n_unit_federate: int = Field(1, description="单元联邦数量")
    n_transmit_federate: int = Field(1, description="通信联邦数量")
    n_topology_federate: int = Field(1, description="拓扑联邦数量")

    time: float = Field(0.0, description="起始时间")
    max_run_time: float = Field(10000.0, description="最大运行时间")
    lookahead: float = Field(0.001, description="lookahead")
    log_level: int = Field(logging.INFO, description="日志等级")
    random_seed: Optional[int] = Field(None, description="随机种子")
    speed_limit: Optional[float] = Field(None, description="仿真速度上限")
    
    team_configs: Dict[Team, TeamConfig] = Field(
        default_factory=lambda: {
            team: TeamConfig(networking_freq_band=freq_band.model_copy())
            for team, freq_band in NETWORKING_FREQ_BANDS.items()
        },
        description="队伍配置",
    )
    unit_datas: List[UnitData] = Field(default_factory=list, description="节点数据")
    radio_transmitters: List[RadioTransmitter] = Field(default_factory=list, description="发射机数据")
    radio_receivers: List[RadioReceiver] = Field(default_factory=list, description="接收机数据")
    radio_paths: List[RadioPath] = Field(default_factory=list, description="链路数据")

    max_comm_range: float = Field(10000.0, description="通信范围")
    transmit_interval: float = Field(1e-6, description="通信间隔")
    radio_propagation_speed_mps: float = Field(299792458.0, description="无线传播速度(m/s)")
    radio_noise_figure_db: float = Field(0.0, description="无线接收机噪声系数(dB)")
    update_interval: float = Field(0.1, gt=0, allow_inf_nan=False, description="状态更新间隔")
    topology_update_interval: float = Field(5.0, gt=0, allow_inf_nan=False, description="拓扑更新间隔")
    simple_record_lifetime: float = Field(0.1, description="记录生命周期")
    task_lifetime: float = Field(200.0, description="任务生命周期")
    
    federation_name: str = Field("SimEnv", description="联邦名称")
    rtinode_address: str = Field("rti://127.0.0.1:14321", description="RTI 节点地址")
    fom_path: str = Field("./sim_env/simenv.xml", description="FOM 文件路径")
    auto_start: bool = Field(False, description="初始化后是否自动开始运行")
    protocol_sim_address: str = Field("10.10.20.15:9000", description="协议模拟服务地址")
    enable_protocol_sim: bool = Field(True, description="是否启用协议模拟服务")
    task_assign_address: str = Field("10.10.20.15:9200", description="任务分配服务地址")
    topology_construction_address: str = Field("10.10.20.15:34561", description="拓扑构建服务地址")

    @model_validator(mode="after")
    def validate_network_interfaces(self) -> "SimulationConfig":
        for unit in self.unit_datas:
            names, txids, rxids, addresses, macs = set(), set(), set(), set(), set()
            for interface in unit.network_interfaces:
                if not interface.name or interface.txid < 0 or interface.rxid < 0:
                    raise ValueError('network interface requires a name and nonnegative radio IDs')
                if not 68 <= interface.mtu <= 65535:
                    raise ValueError('IPv4 interface MTU must be between 68 and 65535')
                if not re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', interface.mac):
                    raise ValueError('MAC must contain six colon-separated octets')
                octets = bytes.fromhex(interface.mac.replace(':', ''))
                if octets[0] & 1 or not any(octets):
                    raise ValueError('MAC must be a nonzero unicast address')
                interface.mac = interface.mac.lower()
                if not interface.addresses:
                    raise ValueError('network interface requires at least one IPv4 address')
                for text in (*interface.addresses, interface.source_address):
                    address = IPv4Address(text)
                    if (address.is_unspecified or address.is_multicast or address.is_loopback
                            or address.is_reserved or int(address) == 0xffffffff):
                        raise ValueError('interface requires usable IPv4 unicast addresses')
                if len(set(interface.addresses)) != len(interface.addresses):
                    raise ValueError('interface addresses must be unique')
                if interface.source_address not in interface.addresses:
                    raise ValueError('source_address must belong to its interface')
                if (interface.name in names or interface.txid in txids or interface.rxid in rxids
                        or addresses.intersection(interface.addresses) or interface.mac in macs):
                    raise ValueError('interfaces require distinct names, radios, addresses and MACs')
                if interface.txid not in unit.txids or interface.rxid not in unit.rxids:
                    raise ValueError('interface radios must belong to the unit')
                names.add(interface.name)
                txids.add(interface.txid)
                rxids.add(interface.rxid)
                addresses.update(interface.addresses)
                macs.add(interface.mac)
        return self

    @model_validator(mode="after")
    def validate_protocol_resources(self) -> "SimulationConfig":
        units = {unit.uid: unit for unit in self.unit_datas}
        transmitters = {radio.id: radio for radio in self.radio_transmitters}
        receivers = {radio.id: radio for radio in self.radio_receivers}
        for radio in (*self.radio_transmitters, *self.radio_receivers):
            unit = units.get(radio.host_uid)
            if unit is not None and radio.protocol_type not in unit.protocol_types:
                raise ValueError(
                    f'Unit {unit.uid} has not enabled {radio.protocol_type.name} for radio {radio.id}'
                )
        olsrv2_txids = {radio.id for radio in self.radio_transmitters
                        if radio.protocol_type == ProtocolType.OLSRv2}
        olsrv2_rxids = {radio.id for radio in self.radio_receivers
                        if radio.protocol_type == ProtocolType.OLSRv2}
        for radios, ids in ((self.radio_transmitters, olsrv2_txids),
                            (self.radio_receivers, olsrv2_rxids)):
            if any(sum(radio.id == rid for radio in radios) != 1 for rid in ids):
                raise ValueError('OLSRv2 radio IDs must identify exactly one device')
        bound_txids, bound_rxids, addresses, macs = set(), set(), set(), set()
        for unit in self.unit_datas:
            uid = unit.uid
            if len(set(unit.txids)) != len(unit.txids) or len(set(unit.rxids)) != len(unit.rxids):
                raise ValueError(f'Unit {uid} declares duplicate transmitter or receiver IDs')
            protocols = unit.protocol_types
            if len(set(protocols)) != len(protocols):
                raise ValueError(f'Unit {uid} declares duplicate protocol types')
            team_config = self.team_configs.get(unit.team)
            networking_pairs = [(ProtocolType.Base, 0)]
            if team_config is not None and team_config.link16 is not None:
                networking_pairs.append((ProtocolType.Link16, team_config.link16.radio_index))
            for protocol, index in networking_pairs:
                if protocol not in protocols:
                    continue
                if index >= min(len(unit.txids), len(unit.rxids)):
                    raise ValueError(f'Unit {uid} must declare a {protocol.name} networking TX/RX pair')
                tx = transmitters.get(unit.txids[index])
                rx = receivers.get(unit.rxids[index])
                if any(
                    radio is not None and (radio.host_uid != uid or radio.protocol_type != protocol)
                    for radio in (tx, rx)
                ):
                    raise ValueError(f'Unit {uid} networking TX/RX pair must use {protocol.name}')
            interfaces = unit.network_interfaces
            olsrv2_enabled = ProtocolType.OLSRv2 in protocols
            if olsrv2_enabled:
                if team_config is None or team_config.olsrv2_config is None or not interfaces:
                    raise ValueError(f'OLSRv2 node {uid} requires team protocol parameters and local interfaces')
            if not interfaces:
                continue
            if sum(data.uid == uid for data in self.unit_datas) != 1:
                raise ValueError(f'network node {uid} must identify exactly one unit')
            owned = {address for interface in interfaces for address in interface.addresses}
            if addresses.intersection(owned):
                raise ValueError('network addresses must be unique across nodes and teams')
            addresses.update(owned)
            for interface in interfaces:
                tx, rx = transmitters.get(interface.txid), receivers.get(interface.rxid)
                if (tx is None or rx is None or tx.host_uid != uid or rx.host_uid != uid
                        or tx.protocol_type != rx.protocol_type
                        or interface.txid not in unit.txids or interface.rxid not in unit.rxids):
                    raise ValueError(f'network node {uid} has invalid local TX/RX bindings')
                if olsrv2_enabled and tx.protocol_type != ProtocolType.OLSRv2:
                    raise ValueError(f'OLSRv2 node {uid} requires OLSRv2 interface radios')
                if tx.freq_band.bandwidth <= 0 or rx.freq_band.bandwidth <= 0:
                    raise ValueError(f'network node {uid} requires nonempty TX/RX frequency bands')
                if tx.freq_band != rx.freq_band:
                    raise ValueError(f'network node {uid} TX/RX frequency bands must match')
                if interface.mac in macs:
                    raise ValueError('network interface MACs must be unique')
                macs.add(interface.mac)
                if olsrv2_enabled:
                    if interface.txid in bound_txids or interface.rxid in bound_rxids:
                        raise ValueError('OLSRv2 radio bindings must be unique')
                    bound_txids.add(interface.txid)
                    bound_rxids.add(interface.rxid)
        for team, team_config in self.team_configs.items():
            if ProtocolType.OLSRv2 in team_config.tdma:
                raise ValueError('OLSRv2 does not support a generic TDMA schedule')
            if ProtocolType.Link16 in team_config.tdma:
                raise ValueError('Link16 uses link16.resources instead of a generic TDMA schedule')
            for protocol, schedule in team_config.tdma.items():
                owners = {owner for owner in schedule.slots if owner is not None}
                tx_owners = {
                    radio.host_uid for radio in self.radio_transmitters
                    if radio.host_uid in units
                    and units[radio.host_uid].team == team
                    and radio.protocol_type == protocol
                }
                if owners != tx_owners:
                    raise ValueError(
                        f"TDMA {team.name}/{protocol.name}: slot owners {sorted(owners)} "
                        f"must match transmitter owners {sorted(tx_owners)}"
                    )
            link16_owners = {
                radio.host_uid for radio in self.radio_transmitters
                if radio.host_uid in units
                and units[radio.host_uid].team == team
                and radio.protocol_type == ProtocolType.Link16
            }
            plan = team_config.link16
            if plan is None:
                if link16_owners:
                    raise ValueError(f'Link16 team {team.name} requires a network plan')
                continue
            planned_owners = {resource.tx_uid for resource in plan.resources}
            if planned_owners != link16_owners:
                raise ValueError(
                    f'Link16 {team.name}: resource owners {sorted(planned_owners)} '
                    f'must match transmitter owners {sorted(link16_owners)}'
                )
        if bound_txids != olsrv2_txids or bound_rxids != olsrv2_rxids:
            raise ValueError('OLSRv2 configuration must cover every OLSRv2 transmitter and receiver')
        return self

    @classmethod
    def _expand_env_refs(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        antenna_patterns = data.pop("antenna_patterns", None)
        if not antenna_patterns:
            return data

        def expand_radio_patterns(radios: Any) -> Any:
            if not isinstance(radios, list):
                return radios
            expanded = []
            for radio in radios:
                if not isinstance(radio, dict):
                    expanded.append(radio)
                    continue
                antenna_pattern = radio.get("antenna_pattern")
                if not isinstance(antenna_pattern, int):
                    expanded.append(radio)
                    continue
                radio = dict(radio)
                radio["antenna_pattern"] = antenna_patterns[antenna_pattern]
                expanded.append(radio)
            return expanded

        data["radio_transmitters"] = expand_radio_patterns(data.get("radio_transmitters"))
        data["radio_receivers"] = expand_radio_patterns(data.get("radio_receivers"))
        return data

    @staticmethod
    def _compact_env_refs(env_dict: Dict[str, Any]) -> Dict[str, Any]:
        antenna_patterns = env_dict.get("antenna_patterns", [])
        if not antenna_patterns:
            for radios in (env_dict.get("radio_transmitters"), env_dict.get("radio_receivers")):
                if not isinstance(radios, list):
                    continue
                for radio in radios:
                    if not isinstance(radio, dict):
                        continue
                    antenna_pattern = radio.get("antenna_pattern")
                    if isinstance(antenna_pattern, dict) and antenna_pattern not in antenna_patterns:
                        antenna_patterns.append(antenna_pattern)
            env_dict["antenna_patterns"] = antenna_patterns
        pattern_indices = {
            json.dumps(pattern, sort_keys=True): index
            for index, pattern in enumerate(antenna_patterns)
        }
        empty_freq_band = {"freq_min": 0, "freq_max": 0}
        default_attitude = {"roll": 0.0, "pitch": 0.0, "yaw": 0.0}

        def compact_radio(radios: Any) -> None:
            if not isinstance(radios, list):
                return
            for radio in radios:
                if not isinstance(radio, dict):
                    continue
                antenna_pattern = radio.get("antenna_pattern")
                if isinstance(antenna_pattern, dict):
                    pattern_key = json.dumps(antenna_pattern, sort_keys=True)
                    if pattern_key in pattern_indices:
                        radio["antenna_pattern"] = pattern_indices[pattern_key]
                if radio.get("freq_band") == empty_freq_band:
                    radio.pop("freq_band")
                if radio.get("attitude") == default_attitude:
                    radio.pop("attitude")

        compact_radio(env_dict.get("radio_transmitters"))
        compact_radio(env_dict.get("radio_receivers"))
        return env_dict

    @classmethod
    def from_env_dict(cls, data: Dict[str, Any]) -> "SimulationConfig":
        return cls.model_validate(cls._expand_env_refs(data))

    @classmethod
    def from_env_file(cls, path: str | Path) -> "SimulationConfig":
        with Path(path).open("r", encoding="utf-8") as file:
            env_dict = json.load(file)
        return cls.from_env_dict(env_dict)

    def to_env_dict(self) -> Dict[str, Any]:
        env_dict = self.model_dump(mode="json", exclude_none=False)
        return self._compact_env_refs(env_dict)

    def to_env_file(self, path: str | Path) -> None:
        with Path(path).open("w", encoding="utf-8") as file:
            json.dump(self.to_env_dict(), file, indent=4, ensure_ascii=False)

    @property
    def freq_ranges(self) -> List[FrequencyRange]:
        ranges = {
            freq_range.__tuple__(): freq_range
            for team_config in self.team_configs.values()
            for freq_range in team_config.freq_ranges
        }
        return list(ranges.values())
