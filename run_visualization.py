import argparse
import logging

from hla import FOMRegistry
from sim_env.schemas import SimulationConfig
from visualization import PygameVisualizer

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="启动仿真可视化")
    parser.add_argument(
        "--config",
        default="resources/init_envs/offline_41_41.json",
        help="仿真场景配置文件",
    )
    args = parser.parse_args()
    config = SimulationConfig.from_env_file(args.config)
    logging.getLogger().setLevel(config.log_level)
    logging.info("加载场景: %s", args.config)
    FOMRegistry.generate_xml(config.fom_path)
    visualizer = PygameVisualizer(config=config, fom_path=config.fom_path)
    visualizer._run()
