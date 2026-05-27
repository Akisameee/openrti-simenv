from pydantic import BaseModel, model_validator, ConfigDict, Field
import time
import logging
from functools import cached_property
from typing import *

from sim_env.base import *
from sim_env.units import *
from sim_env.links import *
from sim_env.mobility import *
from sim_env.radios import *
from sim_env.radios import FrequencyBand, FrequencyRange

RED_SPAWN_POSITION = (118.6, 25.5, 1000.0)
BLUE_SPAWN_POSITION = (118.4, 25.5, 1000.0)

FREQ_RANGES = [
    FrequencyRange(
        name="LINK11_HF", freq_min=2e6, freq_max=29.9999e6,
        protocol_type=ProtocolType.LINK11, split_interval=1e5, n_split=64
    ),
    FrequencyRange(
        name="LINK11_UHF", freq_min=225e6, freq_max=399.975e6,
        protocol_type=ProtocolType.LINK11, split_interval=1e6, n_split=64
    ),
    FrequencyRange(
        name="LINK16_UHF", freq_min=960e6, freq_max=1215e6,
        protocol_type=ProtocolType.LINK16, split_interval=3e6, n_split=64
    ),
]

class AntennaConfig(BaseModel):
    type: Optional[AntennaType] = Field(None)
    attitude: Optional[Attitude] = Field(None)
    max_gain: float = Field(5.0)
    min_gain: float = Field(-13.5)
    azimuth_width: float = Field(1.5)
    elevation_width: float = Field(1.0)
    azimuth_decay: float = Field(0.5)
    elevation_decay: float = Field(0.5)

class TeamConfig(BaseModel):
    link_update_interval: float = Field(10.0, description="链路更新间隔")
    heartbeat_interval: float = Field(5.0, description="心跳间隔")
    networking_freq_band: FrequencyBand = Field(
        default_factory=lambda: FrequencyBand.from_midpoint(3e7, 1e5),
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

    antenna_config: AntennaConfig = Field(default_factory=AntennaConfig, description="天线配置")
    
    task_assign_interval: float = Field(20.0, description="任务分配间隔")

    model_config: ConfigDict = ConfigDict(arbitrary_types_allowed=True)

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
    n_transmit_federate: int = Field(1, description="链路联邦数量")
    n_topology_federate: int = Field(1, description="拓扑联邦数量")

    time: float = Field(0.0, description="起始时间")
    max_run_time: float = Field(10000.0, description="最大运行时间")
    lookahead: float = Field(0.001, description="lookahead")
    log_level: int = Field(logging.INFO, description="日志等级")
    random_seed: Optional[int] = Field(None, description="随机种子")
    
    team_configs: Dict[Team, TeamConfig] = Field({
        Team.RED: TeamConfig(), Team.BLUE: TeamConfig()
    }, description="队伍配置")
    unit_datas: List[UnitData] = Field(default_factory=list, description="节点数据")
    link_datas: List[LinkData] = Field(default_factory=list, description="链路数据")

    max_comm_range: float = Field(10000.0, description="通信范围")
    transmit_interval: float = Field(1e-6, description="通信间隔")
    radio_propagation_speed_mps: float = Field(299792458.0, description="无线传播速度(m/s)")
    radio_noise_figure_db: float = Field(0.0, description="无线接收机噪声系数(dB)")
    update_interval: float = Field(0.1, description="状态更新间隔")
    topology_update_interval: float = Field(5.0, description="拓扑更新间隔")
    simple_record_lifetime: float = Field(0.1, description="记录生命周期")
    task_lifetime: float = Field(200.0, description="任务生命周期")
    
    federation_name: str = Field("SimEnv", description="联邦名称")
    rtinode_address: str = Field("rti://127.0.0.1:14321", description="RTI 节点地址")
    protocol_sim_address: str = Field("10.10.20.15:9000", description="协议模拟服务地址")
    enable_protocol_sim: bool = Field(True, description="是否启用协议模拟服务")
    task_assign_address: str = Field("10.10.20.15:9200", description="任务分配服务地址")
    topology_construction_address: str = Field("10.10.20.15:34561", description="拓扑构建服务地址")

    @property
    def freq_ranges(self) -> List[FrequencyRange]:
        ranges = {
            freq_range.__tuple__(): freq_range
            for team_config in self.team_configs.values()
            for freq_range in team_config.freq_ranges
        }
        return list(ranges.values())

    @model_validator(mode="after")
    def clamp_topology_federate_count(self) -> "SimulationConfig":
        max_topology_federate = len(Team)
        if self.n_topology_federate > max_topology_federate:
            self.n_topology_federate = max_topology_federate
        for unit_data in self.unit_datas:
            team_config = self.team_configs[unit_data.team]
            for antenna in unit_data.antennas:
                if antenna.type == AntennaType.OMNI:
                    antenna.freq_band = team_config.networking_freq_band.model_copy()
        return self


