import copy
import sys
import os
sys.path.insert(0, os.path.abspath("."))

from sim_env.configs import SimulationConfig
from sim_env.configs.build_default import *
from sim_env.configs.utils import *
import zipfile

def save_env(env_dict: dict, name: str):
    SimulationConfig.from_env_dict(env_dict).to_env_file(
        f"./sim_env/configs/init_envs/{name}.json"
    )
    print(f"保存环境配置: {name}")

def archive_envs(source_dir: str, output_zip: str):
    if not os.path.exists(source_dir):
        print(f"错误: 目录 {source_dir} 不存在")
        return
    with zipfile.ZipFile(output_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(source_dir):
            for file in files:
                if file.endswith('.json'):
                    file_path = os.path.join(root, file)
                    zipf.write(file_path, arcname=file)
    print(f"所有 JSON 配置已打包至: {os.path.abspath(output_zip)}")

# # ========================= 基础配置 =========================
base_41_41 = generate_init_env()
save_env(base_41_41, "base_41_41")

offline_41_41 = generate_init_env(enable_protocol_sim=False)
save_env(offline_41_41, "offline_41_41")

# ========================= 大规模仿真配置 =========================
LARGE_SPWAN_POS = {
    Team.Red: Position.from_lla(119.0, 25.5, 1000.0),
    Team.Blue: Position.from_lla(118.0, 25.5, 1000.0)
}
LARGE_SPWAN_RADIUS = {Team.Red: 100000.0, Team.Blue: 100000.0}
base_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.Red: (200, 100, 100, 100),
        Team.Blue: (200, 100, 100, 100)
    },
    n_unit_federate=5,
    n_link_federate=5
)
save_env(base_501_501, "base_501_501")

offline_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.Red: (200, 100, 100, 100),
        Team.Blue: (200, 100, 100, 100)
    },
    enable_protocol_sim=False,
    n_unit_federate=5,
    n_link_federate=5
)
save_env(offline_501_501, "offline_501_501")

# archive_envs("./sim_env/configs/init_envs/", "init_envs.zip")
