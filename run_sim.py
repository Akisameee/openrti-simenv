from sim_env.hla import FOMRegistry
from sim_env.mobility import Pose, Position
from sim_env.units import UnitData, UnitType
from sim_env.base import Team

unit_data = UnitData(
    uid=1,
    name="test",
    type=UnitType.BASE,
    team=Team.BLUE,
    pose=Pose.from_pos(Position.from_lla(12.3, 45.6, 7890), 1.11, 2.22, 3.33),
    target=Pose.from_pos(Position.from_lla(32.1, 65.4, 1000), 4.44, 5.55, 6.66),
)
print(unit_data)

b = Pose.encode(unit_data.pose)
print(b)
print(Pose.decode(b))

b = Position.encode(unit_data.pose)
print(b)
print(Position.decode(b))

b = Team.encode(unit_data.team)
print(b)
print(Team.decode(b).name)


FOMRegistry.generate_xml("./sim_env/simenv.xml")