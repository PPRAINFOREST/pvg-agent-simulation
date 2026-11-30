"""局部米 ⇄ 经纬度投影（移植自前端 core/geo/projector.ts）。

坐标：东 = x，北 = y。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MLAT = 111320.0

LngLat = tuple[float, float]
LocalPoint = tuple[float, float]


@dataclass
class Projector:
    origin: LngLat
    mlat: float
    mlng: float

    def ll(self, x: float, y: float, anchor: LngLat | None = None) -> LngLat:
        a = anchor or self.origin
        return (a[0] + x / self.mlng, a[1] + y / self.mlat)

    def inverse(self, lng: float, lat: float, anchor: LngLat | None = None) -> LocalPoint:
        a = anchor or self.origin
        return ((lng - a[0]) * self.mlng, (lat - a[1]) * self.mlat)

    def rect_ring(self, cx: float, cy: float, w: float, h: float, anchor: LngLat | None = None):
        x0, x1 = cx - w / 2, cx + w / 2
        y0, y1 = cy - h / 2, cy + h / 2
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        return [[self.ll(x, y, anchor) for x, y in corners]]


def create_projector(origin: LngLat) -> Projector:
    mlng = MLAT * math.cos(math.radians(origin[1]))
    return Projector(origin=origin, mlat=MLAT, mlng=mlng)
