from sim_env.hla import FOMRegistry
from sim_env.mobility import Pose, Position
from sim_env.units import UnitData, UnitType
from sim_env.base import Team
print(UnitData(
    uid=1,
    name="test",
    type=UnitType.BASE,
    team=Team.RED,
    pose=Pose.from_pos(Position.from_lla(10.0, 10.0, 1000)),
    target=Pose.from_pos(Position.from_lla(10.0, 10.0, 1000)),
))

FOMRegistry.generate_xml("./sim_env/simenv.xml")