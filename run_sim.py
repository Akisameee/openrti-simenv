from hla import FOMRegistry
from sim_env.mobility import Pose, Position
from sim_env.units import UnitData, UnitType
from sim_env.base import Team
from sim_env.monitor import MonitorFederate
from sim_env.configs import SimulationConfig

if __name__ == '__main__':
    FOMRegistry.generate_xml("./sim_env/simenv.xml")
    monitor = MonitorFederate(
        config=SimulationConfig(
            unit_datas=[
                UnitData(
                    uid=0,
                    name="TEST_RED_0",
                    type=UnitType.BASE,
                    team=Team.RED,
                    pose=Pose.from_pos(Position.from_lla(118.5, 25.6, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=1,
                    name="TEST_BLUE_1",
                    type=UnitType.BASE,
                    team=Team.BLUE,
                    pose=Pose.from_pos(Position.from_lla(118.5, 25.4, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=2,
                    name="TEST_RED_2",
                    type=UnitType.BASE,
                    team=Team.RED,
                    pose=Pose.from_pos(Position.from_lla(118.5, 25.61, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=3,
                    name="TEST_BLUE_3",
                    type=UnitType.BASE,
                    team=Team.BLUE,
                    pose=Pose.from_pos(Position.from_lla(118.5, 25.39, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                )
            ]
        ),
        fom_path="./sim_env/simenv.xml"
    )
    monitor._run()