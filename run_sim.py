from sim_env.mobility.base import Position, Pose
from sim_env.hla import FOMRegistry

position = Position.from_lla(118.5, 25.5, 1000.0)
print(position.enu)

FOMRegistry.generate_xml("./sim_env/simenv.xml")