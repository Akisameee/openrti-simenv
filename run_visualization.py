from hla import FOMRegistry
from sim_env.configs import SimulationConfig, get_env
from visualization import PygameVisualizer

if __name__ == '__main__':
    FOMRegistry.generate_xml("./sim_env/simenv.xml")
    visualizer = PygameVisualizer(
        config=SimulationConfig(**get_env("offline_41_41")),
        # config=SimulationConfig(**get_env("offline_501_501")),
        fom_path="./sim_env/simenv.xml"
    )
    visualizer._run()
