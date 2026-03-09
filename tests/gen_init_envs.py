import json
import copy
import sys
import os
sys.path.insert(0, os.path.abspath("."))

from sim_env.configs import SimulationConfig
from sim_env.configs.build_default import *
from sim_env.configs.utils import *
import zipfile

def save_env(env_dict: dict, name: str):
    with open(f"./sim_env/configs/init_envs/{name}.json", "w") as f:
        json.dump(SimulationConfig.model_validate(env_dict).model_dump(exclude_none=False), f, indent=4)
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

# # ========================= 无初始侦察任务 =========================
# peace_41_41 = generate_init_env()
# for unit in peace_41_41["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
# save_env(peace_41_41, "peace_41_41")

# peace_41_1 = generate_init_env(team_n_units={
#     Team.RED: (15, 10, 10, 5),
#     Team.BLUE: (0, 0, 0, 0)
# })
# for unit in peace_41_1["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
# save_env(peace_41_1, "peace_41_1")

# peace_1_41 = generate_init_env(team_n_units={
#     Team.RED: (0, 0, 0, 0),
#     Team.BLUE: (15, 10, 10, 5)
# })
# for unit in peace_1_41["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
# save_env(peace_1_41, "peace_1_41")

# # ========================= 红方任务重构 =========================
# auto_task_reconstruction_41_41 = generate_init_env(team_config_kwargs={
#     Team.RED: {"task_reconstruction_type": "QUICK_ADJUSTMENT"},
#     Team.BLUE: {"task_reconstruction_type": "RANDOM"}
# })
# save_env(auto_task_reconstruction_41_41, "auto_task_reconstruction_41_41")

# # ========================= 红方抗毁拓扑 =========================
# resilient_41_41 = generate_init_env(team_config_kwargs={
#     Team.RED: {
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#     },
#     Team.BLUE: {
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#     }
#     Team.RED: {
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#     },
#     Team.BLUE: {
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#     }
# })
# save_env(resilient_41_41, "resilient_41_41")

# # ========================= 默认配置 =========================
# default_41_41 = generate_init_env(team_config_kwargs={
#     Team.RED: {
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#     },
#     Team.BLUE: {
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#     }
# })
# save_env(default_41_41, "default_41_41")

# # ========================= 信道模型测试配置 =========================
# ts4_path_loss_41_41 = generate_init_env(team_config_kwargs={
#     Team.RED: {
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#     },
#     Team.BLUE: {
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#     }
#     Team.RED: {
#         "topology_construction_type": "RESILIENT_GRAPH",
#         "topology_reconstruction_type": "RESILIENT_GRAPH"
#     },
#     Team.BLUE: {
#         "topology_construction_type": "MINIMUM_SPANNING_TREE",
#         "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#     }
# })
# # 设置为固定距离地面 50m 高度
# for unit in ts4_path_loss_41_41["units"]:
#     unit["pose"]["alt"] = querier.query_point(unit["pose"]["lon"], unit["pose"]["lat"]) + 50.0
# save_env(ts4_path_loss_41_41, "ts4_path_loss_41_41")

# # ========================= 异构互联配置 =========================
# no_converters_36_1 = generate_init_env(
#     team_n_units={
#         Team.RED: (15, 10, 10, 0),
#         Team.BLUE: (0, 0, 0, 0)
#     },
#     team_config_kwargs={
#         Team.RED: {
#             "topology_construction_type": "RESILIENT_GRAPH",
#             "topology_reconstruction_type": "RESILIENT_GRAPH"
#         },
#         Team.BLUE: {
#             "topology_construction_type": "MINIMUM_SPANNING_TREE",
#             "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#         }
#         Team.RED: {
#             "topology_construction_type": "RESILIENT_GRAPH",
#             "topology_reconstruction_type": "RESILIENT_GRAPH"
#         },
#         Team.BLUE: {
#             "topology_construction_type": "MINIMUM_SPANNING_TREE",
#             "topology_reconstruction_type": "MINIMUM_SPANNING_TREE"
#         }
#     }
# )
# for unit in no_converters_36_1["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
# for unit in no_converters_36_1["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
# save_env(no_converters_36_1, "no_converters_36_1")

# # ========================= 链路仿真测试配置 =========================
# protocol_sim_41_41 = generate_init_env(
#     team_n_units={
#         Team.RED: (40, 0, 0, 0),
#         Team.BLUE: (0, 40, 0, 0)
#     },
#     team_config_kwargs={
#         Team.RED: {
#             "topology_construction_type": "RESILIENT_GRAPH",
#             "topology_reconstruction_type": "RESILIENT_GRAPH"
#         },
#         Team.BLUE: {
#             "topology_construction_type": "RESILIENT_GRAPH",
#             "topology_reconstruction_type": "RESILIENT_GRAPH"
#         }
#     }
# )

# center_pos = Position.from_lla(118.5, 25.5, 1000.0)
# for unit in protocol_sim_41_41["units"]:
#     if "all_tasks" in unit:
#         del unit["all_tasks"]
#     unit["pose"]["alt"] = querier.query_point(unit["pose"]["lon"], unit["pose"]["lat"]) + 50.0

# env = SimEnv.from_dict(protocol_sim_41_41)
# env.topology_managers[Team.RED].construct_graph()
# env.team_configs[Team.RED].topology_construction_type = TopologyConstructionType.NONE
# env.team_configs[Team.RED].topology_reconstruction_type = TopologyConstructionType.NONE
# env.team_configs[Team.RED].task_assignment_type = TaskAssignmentType.NONE
# env.team_configs[Team.RED].task_reconstruction_type = TaskReconstructionType.NONE

# env.topology_managers[Team.BLUE].construct_graph()
# env.team_configs[Team.BLUE].topology_construction_type = TopologyConstructionType.NONE
# env.team_configs[Team.BLUE].topology_reconstruction_type = TopologyConstructionType.NONE
# env.team_configs[Team.BLUE].task_assignment_type = TaskAssignmentType.NONE
# env.team_configs[Team.BLUE].task_reconstruction_type = TaskReconstructionType.NONE
# protocol_sim_41_41 = env.to_dict(mode="full")

# save_env(protocol_sim_41_41, "protocol_sim_41_41")

# ========================= 大规模仿真配置 =========================
LARGE_SPWAN_POS = {
    Team.RED: Position.from_lla(119.0, 25.5, 1000.0),
    Team.BLUE: Position.from_lla(118.0, 25.5, 1000.0)
}
LARGE_SPWAN_RADIUS = {Team.RED: 100000.0, Team.BLUE: 100000.0}
base_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.RED: (200, 100, 100, 100),
        Team.BLUE: (200, 100, 100, 100)
    },
    n_unit_federate=5,
    n_link_federate=5
)
save_env(base_501_501, "base_501_501")

offline_501_501 = generate_init_env(
    team_spawn_pos=LARGE_SPWAN_POS,
    team_spawn_radius=LARGE_SPWAN_RADIUS,
    team_n_units={
        Team.RED: (200, 100, 100, 100),
        Team.BLUE: (200, 100, 100, 100)
    },
    enable_protocol_sim=False,
    n_unit_federate=5,
    n_link_federate=5
)
save_env(offline_501_501, "offline_501_501")

# archive_envs("./sim_env/configs/init_envs/", "init_envs.zip")