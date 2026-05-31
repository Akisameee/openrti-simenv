from hla import FOMRegistry
from sim_env.mobility import Pose, Position
from sim_env.units import UnitData, UnitType
from sim_env.base import Team
from sim_env.monitor_federate import MonitorFederate
from sim_env.configs import SimulationConfig

if __name__ == '__main__':
    FOMRegistry.generate_xml("./sim_env/simenv.xml")
    monitor = MonitorFederate(
        config=SimulationConfig(
            unit_datas=[
                UnitData(
                    uid=0,
                    name="TEST_RED_0",
                    type=UnitType.Base,
                    team=Team.Red,
                    pose=Pose.from_pos(Position.from_lla(118.6, 25.5, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=1,
                    name="TEST_BLUE_1",
                    type=UnitType.Base,
                    team=Team.Blue,
                    pose=Pose.from_pos(Position.from_lla(118.4, 25.5, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=2,
                    name="TEST_RED_2",
                    type=UnitType.Base,
                    team=Team.Red,
                    pose=Pose.from_pos(Position.from_lla(118.61, 25.5, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                ),
                UnitData(
                    uid=3,
                    name="TEST_BLUE_3",
                    type=UnitType.Base,
                    team=Team.Blue,
                    pose=Pose.from_pos(Position.from_lla(118.39, 25.5, 1000)),
                    target=Pose.from_pos(Position.from_lla(118.5, 25.5, 1000))
                )
            ]
        ),
        fom_path="./sim_env/simenv.xml"
    )
    monitor._run()