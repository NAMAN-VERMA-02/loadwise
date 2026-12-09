"""Vehicles, orders and a seeded generator for fleet scenarios.

Units: centimetres and kilograms. The sizes, payloads and axle positions
are round numbers in the range of real European vans and rigid trucks, not
the spec sheet of any one model.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .model import BoxType, Vehicle

# Axle x positions are in cargo coordinates: the front axle sits under the
# cab, ahead of the cargo box, so it is negative. Axle limits are the payload
# each axle may take on top of the empty vehicle.
VEHICLES = {
    "van": Vehicle("van", 420, 200, 190, max_weight=1200,
                   front_axle_x=-110, rear_axle_x=270, front_axle_max=550, rear_axle_max=900),
    "rigid": Vehicle("rigid", 620, 245, 240, max_weight=4000,
                     front_axle_x=-150, rear_axle_x=420, front_axle_max=1700, rear_axle_max=3000),
    "box": Vehicle("box", 720, 248, 250, max_weight=6500,
                   front_axle_x=-170, rear_axle_x=500, front_axle_max=2600, rear_axle_max=4800),
}

# name: (l, w, h, kg, fragile, may tip over)
CATALOG = {
    "carton-m": (60, 40, 40, 12, False, True),
    "carton-l": (80, 60, 60, 20, False, True),
    "crate": (60, 40, 32, 15, False, True),
    "roll": (120, 50, 50, 40, False, True),
    "glassware": (60, 50, 50, 18, True, False),
    "tv": (120, 25, 80, 22, True, False),
    "appliance": (70, 70, 90, 55, False, False),
    "drum": (60, 60, 95, 180, False, False),
    "half-pallet": (80, 60, 100, 150, False, False),
}


@dataclass(frozen=True)
class Order:
    """Everything one customer gets. All of it travels on the same truck."""

    id: str
    stop: int  # position on the route; 1 = delivered first
    types: tuple[BoxType, ...]

    @property
    def volume(self) -> int:
        return sum(t.volume * t.count for t in self.types)

    @property
    def weight(self) -> float:
        return sum(t.weight * t.count for t in self.types)

    @property
    def boxes(self) -> int:
        return sum(t.count for t in self.types)


@dataclass(frozen=True)
class Scenario:
    seed: int
    vehicles: tuple[Vehicle, ...]
    orders: tuple[Order, ...]

    @property
    def fill(self) -> float:
        """Order volume / fleet volume: how tight the day is."""
        return sum(o.volume for o in self.orders) / sum(v.volume for v in self.vehicles)


def make_order(oid: str, stop: int, rng: random.Random) -> Order:
    types = []
    for sku in rng.sample(sorted(CATALOG), rng.randint(1, 3)):
        l, w, h, kg, fragile, tips = CATALOG[sku]
        types.append(BoxType(
            id=f"{oid}/{sku}", dims=(l, w, h), count=rng.randint(1, 6),
            upright=(True, True, True) if tips else (False, False, True),
            weight=kg, fragile=fragile, stop=stop, order=oid,
        ))
    return Order(oid, stop, tuple(types))


def make_scenario(seed: int, fleet=("box", "rigid", "van"), stops: int = 12,
                  fill: float = 0.85) -> Scenario:
    """Orders for `stops` customers along one route, adding orders until
    their volume reaches `fill` times the fleet's volume."""
    rng = random.Random(seed)
    vehicles = tuple(VEHICLES[f] for f in fleet)
    target = fill * sum(v.volume for v in vehicles)
    orders: list[Order] = []
    while sum(o.volume for o in orders) < target:
        stop = rng.randint(1, stops)
        orders.append(make_order(f"o{len(orders) + 1:02d}", stop, rng))
    return Scenario(seed, vehicles, tuple(orders))
