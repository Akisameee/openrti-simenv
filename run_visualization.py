from hla import FOMRegistry
from sim_env.mobility import Pose, Position
from sim_env.units import UnitData, UnitType
from sim_env.base import Team
from sim_env.configs import SimulationConfig, get_env
from visualization import PygameVisualizer

if __name__ == '__main__':
    FOMRegistry.generate_xml("./sim_env/simenv.xml")
    visualizer = PygameVisualizer(
        # config=SimulationConfig(**get_env("offline_41_41")),
        config=SimulationConfig(**get_env("offline_1001_1001")),
        fom_path="./sim_env/simenv.xml"
    )
    visualizer._run()