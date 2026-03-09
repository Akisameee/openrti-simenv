import random
import numpy as np
from pydantic import BaseModel
from typing import Tuple

from sim_env.mobility import *

class Region(BaseModel):

    def rand_rpy(self) -> Tuple[float, float, float]:
        return (
            np.random.uniform(-180.0, 180.0),
            np.random.uniform(-180.0, 180.0),
            np.random.uniform(-180.0, 180.0)
        )
    def rand_pose(self) -> Pose:
        pass
        
class CudeRegion(Region):
    vertex_a: Position
    vertex_b: Position

    def rand_pose(self) -> Pose:
        return Pose.from_enu(
            lon_base=(self.vertex_a.lon + self.vertex_b.lon) / 2,
            lat_base=(self.vertex_a.lat + self.vertex_b.lat) / 2,
            east=np.random.uniform(self.vertex_a.enu[0], self.vertex_b.enu[0]),
            north=np.random.uniform(self.vertex_a.enu[1], self.vertex_b.enu[1]),
            up=np.random.uniform(self.vertex_a.enu[2], self.vertex_b.enu[2]),
            roll=random.uniform(-np.pi, np.pi),
            pitch=random.uniform(-np.pi, np.pi),
            yaw=random.uniform(-np.pi, np.pi)
        )

class SphereRegion(Region):
    center: Position
    radius: float

    def rand_pose(self) -> Pose:
        r = self.radius * np.cbrt(np.random.uniform(0, 1))
        theta = np.random.uniform(0, 2 * np.pi)
        phi = np.arccos(np.random.uniform(-1, 1))
        x = r * np.sin(phi) * np.cos(theta)
        y = r * np.sin(phi) * np.sin(theta)
        z = r * np.cos(phi)
        
        return Pose.from_enu(
            lon_base=self.center.lon,
            lat_base=self.center.lat,
            east=self.center.enu[0] + x,
            north=self.center.enu[1] + y,
            up=self.center.enu[2] + z,
            roll=random.uniform(-np.pi, np.pi),
            pitch=random.uniform(-np.pi, np.pi),
            yaw=random.uniform(-np.pi, np.pi)
        )
    
class CylinderRegion(Region):
    center: Position
    radius: float
    alt_min: float
    alt_max: float

    def rand_pose(self) -> Pose:
        r = self.radius * np.sqrt(np.random.uniform(0, 1))
        theta = np.random.uniform(0, 2 * np.pi) 
        east = self.center.enu[0] + r * np.cos(theta)
        north = self.center.enu[1] + r * np.sin(theta)
        up = np.random.uniform(self.alt_min, self.alt_max)
        return Pose.from_enu(
            lon_base=self.center.lon,
            lat_base=self.center.lat,
            east=east,
            north=north,
            up=up,
            roll=np.random.uniform(-np.pi, np.pi),
            pitch=np.random.uniform(-np.pi, np.pi),
            yaw=np.random.uniform(-np.pi, np.pi)
        )