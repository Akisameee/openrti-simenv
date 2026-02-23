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
print(f"target: {unit_data.target}")
print(f"target bytes: {Pose.decode(b, unit_data.target)}")
print(f"target: {unit_data.target}")

b = Position.encode(unit_data.pose)
print(b)
print(f"position: {Position.decode(b)}")

b = Team.encode(unit_data.team)
print(b)
print(Team.decode(b).name)