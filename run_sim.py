from sim_env.mobility.base import Position, Pose

position = Position.from_lla(118.5, 25.5, 1000.0)
print(position.enu)