"""Plain data types shared by the packer, the checker and the agents.

Units are whatever the caller uses consistently. The fleet scenarios use
centimetres and kilograms; the Bischoff-Ratcliff instances are unitless.

Coordinates: x runs along the vehicle from the cab wall (x = 0) to the door
(x = L), y across, z up. Boxes for the first delivery stop should sit near
the door, so they can come off first.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
from math import inf


@dataclass(frozen=True)
class BoxType:
    """A group of identical boxes. Identical means same size, weight,
    fragility, stop and order, so any of them can stand in for another."""

    id: str
    dims: tuple[int, int, int]
    count: int
    # upright[i] is True if dims[i] may point up (the BR files' 0/1 flags)
    upright: tuple[bool, bool, bool] = (True, True, True)
    weight: float = 0.0
    fragile: bool = False
    stop: int = 0  # 1 = unloaded first; 0 = no delivery order (BR runs)
    order: str = ""

    @property
    def volume(self) -> int:
        l, w, h = self.dims
        return l * w * h

    def orientations(self) -> list[tuple[int, int, int]]:
        """Distinct (l, w, h) rotations whose vertical side is allowed."""
        seen = []
        for i, j, k in permutations(range(3)):
            if not self.upright[k]:
                continue
            o = (self.dims[i], self.dims[j], self.dims[k])
            if o not in seen:
                seen.append(o)
        return seen


@dataclass(frozen=True)
class Vehicle:
    """Cargo space plus the limits the load must respect.

    Axles are modelled as a simple beam: payload weight W with its centre of
    gravity at x splits between a front axle at front_axle_x and a rear axle
    at rear_axle_x (both measured in cargo coordinates, so the front axle is
    usually negative: it sits under the cab). Only payload is counted; the
    limits are payload allowances per axle, not the legal gross axle limits.
    """

    name: str
    L: int
    W: int
    H: int
    max_weight: float = inf
    front_axle_x: float | None = None
    rear_axle_x: float | None = None
    front_axle_max: float = inf
    rear_axle_max: float = inf
    # Driving model, used for routes. Energy is litres for diesel, kWh for
    # electric: per km empty plus per tonne-km of load on board.
    powertrain: str = "diesel"
    speed_kmh: float = 40.0
    energy_per_km: float = 0.0
    energy_per_tonne_km: float = 0.0
    energy_capacity: float = inf  # usable battery (kWh) or tank (L) per shift
    max_shift_h: float = inf

    @property
    def volume(self) -> int:
        return self.L * self.W * self.H

    @property
    def energy_unit(self) -> str:
        return "kWh" if self.powertrain == "electric" else "L"

    def axle_loads(self, weight: float, moment_x: float) -> tuple[float, float]:
        """Payload on (front, rear) axle for total weight and sum(w * x_cog)."""
        if self.front_axle_x is None or self.rear_axle_x is None or weight == 0:
            return 0.0, 0.0
        cog = moment_x / weight
        span = self.rear_axle_x - self.front_axle_x
        rear = weight * (cog - self.front_axle_x) / span
        return weight - rear, rear


@dataclass(frozen=True, slots=True)
class Placed:
    """One box in its final position. (x, y, z) is the corner nearest the
    cab, the left wall and the floor; (l, w, h) are the rotated sizes."""

    type_id: str
    x: int
    y: int
    z: int
    l: int
    w: int
    h: int
    weight: float = 0.0
    fragile: bool = False
    stop: int = 0
    order: str = ""
    seq: int = 0  # load order; the viewer animates by this

    @property
    def x1(self) -> int:
        return self.x + self.l

    @property
    def y1(self) -> int:
        return self.y + self.w

    @property
    def z1(self) -> int:
        return self.z + self.h

    @property
    def volume(self) -> int:
        return self.l * self.w * self.h


@dataclass
class Rules:
    """Which loading rules apply. BR runs switch off everything that their
    data has no fields for (weight, fragility, stops)."""

    min_support: float = 0.70  # share of the base that must rest on something
    lifo: bool = True
    fragile_on_top: bool = True
    check_weight: bool = True


@dataclass
class Load:
    vehicle: Vehicle
    boxes: list[Placed] = field(default_factory=list)

    @property
    def weight(self) -> float:
        return sum(b.weight for b in self.boxes)

    @property
    def moment_x(self) -> float:
        return sum(b.weight * (b.x + b.l / 2) for b in self.boxes)

    @property
    def utilization(self) -> float:
        return sum(b.volume for b in self.boxes) / self.vehicle.volume

    def axle_loads(self) -> tuple[float, float]:
        return self.vehicle.axle_loads(self.weight, self.moment_x)
