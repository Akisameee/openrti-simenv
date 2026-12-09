import argparse
import logging


def main() -> None:
    parser = argparse.ArgumentParser(description="启动仿真")
    parser.add_argument(
        "--config",
        default="resources/init_envs/offline_41_41.json",
        help="仿真场景配置文件",
    )
    parser.add_argument("--headless", action="store_true", help="关闭可视化并自动开始仿真")
    args = parser.parse_args()

    from hla import FOMRegistry
    from sim_env.schemas import SimulationConfig

    if args.headless:
        from sim_env.monitor_federate import MonitorFederate as Runner
    else:
        from visualization import PygameVisualizer as Runner

    config = SimulationConfig.from_env_file(args.config)
    logging.basicConfig(format="[%(processName)s] %(message)s")
    logging.getLogger().setLevel(config.log_level)
    logging.info("加载场景: %s", args.config)
    FOMRegistry.generate_xml(config.fom_path)
    Runner(config=config, fom_path=config.fom_path)._run()


if __name__ == '__main__':
    main()
