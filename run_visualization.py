from hla import FOMRegistry
from sim_env.schemas import SimulationConfig
from visualization import PygameVisualizer

if __name__ == '__main__':
    FOMRegistry.generate_xml("./sim_env/simenv.xml")
    visualizer = PygameVisualizer(
        config=SimulationConfig.from_env_file("resources/init_envs/offline_41_41.json"),
        # config=SimulationConfig.from_env_file("resources/init_envs/offline_501_501.json"),
        fom_path="./sim_env/simenv.xml"
    )
    visualizer._run()
