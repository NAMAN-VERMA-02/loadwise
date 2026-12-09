"""Routes for one truck: visiting order, distance, time, energy and cost.

Distances are great-circle km times a road factor (city roads are longer
than the straight line; 1.3-1.4 is typical). A company with a real distance
matrix can replace Network.km.

Energy per leg = km * (per_km + per_tonne_km * tonnes on board), and the
load drops at every stop, so serving the heavy customers first is cheaper.
Time = driving (km / speed) + service at each stop + handling every box
twice (loading at the depot, unloading at the customer).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt

from .fleet import Config, Order
from .model import Vehicle


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


class Network:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.points = {cfg.depot.id: cfg.depot, **{s.id: s for s in cfg.stops}}
        self.depot = cfg.depot.id
        self._km = lru_cache(maxsize=None)(self._road_km)

    def _road_km(self, a: str, b: str) -> float:
        p, q = self.points[a], self.points[b]
        return haversine_km(p.lat, p.lon, q.lat, q.lon) * self.cfg.costs["road_factor"]

    def km(self, a: str, b: str) -> float:
        return 0.0 if a == b else self._km(*sorted((a, b)))

    def tour_km(self, seq: list[str]) -> float:
        path = [self.depot, *seq, self.depot]
        return sum(self.km(a, b) for a, b in zip(path, path[1:]))


def best_route(stops: set[str], net: Network) -> list[str]:
    """Visiting order: cheapest insertion, then 2-opt until no gain.
    Exact enough for the 3-15 stops a city truck makes."""
    seq: list[str] = []
    for s in sorted(stops, key=lambda s: -net.km(net.depot, s)):  # far first
        best = min(range(len(seq) + 1), key=lambda i: net.tour_km(seq[:i] + [s] + seq[i:]))
        seq.insert(best, s)
    improved = True
    while improved:
        improved = False
        for i in range(len(seq) - 1):
            for j in range(i + 1, len(seq)):
                cand = seq[:i] + seq[i:j + 1][::-1] + seq[j + 1:]
                if net.tour_km(cand) < net.tour_km(seq) - 1e-9:
                    seq, improved = cand, True
    return seq


@dataclass
class Route:
    stops: list[str] = field(default_factory=list)
    km: float = 0.0
    drive_h: float = 0.0
    work_h: float = 0.0  # service at stops + handling boxes
    energy: float = 0.0  # litres or kWh
    cost: float = 0.0
    problem: str = ""  # empty if the route fits the battery/tank and the shift

    @property
    def hours(self) -> float:
        return self.drive_h + self.work_h


def plan_route(vehicle: Vehicle, orders: list[Order], net: Network) -> Route:
    if not orders:
        return Route()
    cfg = net.cfg
    seq = best_route({o.stop for o in orders}, net)
    drop = {s: sum(o.weight for o in orders if o.stop == s) for s in seq}
    on_board = sum(drop.values())
    km = energy = 0.0
    for a, b in zip([net.depot, *seq], [*seq, net.depot]):
        leg = net.km(a, b)
        km += leg
        energy += leg * (vehicle.energy_per_km + vehicle.energy_per_tonne_km * on_board / 1000)
        on_board -= drop.get(b, 0.0)
    boxes = sum(o.boxes for o in orders)
    drive_h = km / vehicle.speed_kmh
    work_h = (sum(net.points[s].service_min for s in seq) / 60
              + 2 * boxes * cfg.costs["handling_s_per_box"] / 3600)
    cost = energy * cfg.price(vehicle) + (drive_h + work_h) * cfg.costs["driver_per_h"]
    problem = ""
    if energy > vehicle.energy_capacity:
        problem = "battery" if vehicle.powertrain == "electric" else "fuel"
    elif drive_h + work_h > vehicle.max_shift_h:
        problem = "shift too long"
    return Route(seq, km, drive_h, work_h, energy, cost, problem)
