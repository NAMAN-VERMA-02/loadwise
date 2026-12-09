"""A company's planning inputs: fleet, depot and customer stops, SKU
catalogue, cost rates and the day's orders. All of it comes from one JSON
config (see configs/demo_company.json), so a company swaps in its own data
instead of editing code. Units: centimetres, kilograms, km, hours.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, replace
from pathlib import Path

from .model import BoxType, Vehicle

DEMO_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "demo_company.json"

VEHICLE_FIELDS = (
    "L", "W", "H", "max_weight", "front_axle_x", "rear_axle_x", "front_axle_max",
    "rear_axle_max", "powertrain", "speed_kmh", "energy_per_km", "energy_per_tonne_km",
    "energy_capacity", "max_shift_h",
)


class ConfigError(ValueError):
    """The config is unusable; the message says which field and why."""


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    lat: float
    lon: float
    service_min: float = 8.0


@dataclass(frozen=True)
class Order:
    """Everything one customer gets. All of it travels on the same truck."""

    id: str
    stop: str  # customer stop id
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
class Config:
    company: str
    currency: str
    costs: dict
    depot: Stop
    stops: tuple[Stop, ...]
    vehicles: tuple[Vehicle, ...]  # one entry per physical truck
    catalogue: dict
    orders_spec: dict
    # what the dispatcher maximises first: "orders" (customers served) or
    # "volume" (cubic metres shipped)
    objective: str = "orders"

    def price(self, vehicle: Vehicle) -> float:
        """Cost of one unit of energy (litre or kWh) for this vehicle."""
        key = "electricity_per_kwh" if vehicle.powertrain == "electric" else "diesel_per_l"
        return self.costs[key]


@dataclass(frozen=True)
class Scenario:
    seed: int
    config: Config
    orders: tuple[Order, ...]

    @property
    def vehicles(self) -> tuple[Vehicle, ...]:
        return self.config.vehicles

    @property
    def fill(self) -> float:
        """Order volume / fleet volume: how tight the day is."""
        return sum(o.volume for o in self.orders) / sum(v.volume for v in self.vehicles)


def load_config(source: str | Path | dict | None = None) -> Config:
    """Read and validate a config from a path, a parsed dict, or the demo."""
    raw = source if isinstance(source, dict) else json.loads(Path(source or DEMO_CONFIG).read_text())
    try:
        return _parse(raw)
    except (KeyError, TypeError) as e:
        raise ConfigError(f"missing or malformed field: {e}") from e


def _parse(raw: dict) -> Config:
    def stop(d: dict) -> Stop:
        s = Stop(str(d["id"]), str(d.get("name", d["id"])), float(d["lat"]), float(d["lon"]),
                 float(d.get("service_min", 8)))
        if not (-90 <= s.lat <= 90 and -180 <= s.lon <= 180):
            raise ConfigError(f"stop {s.id}: latitude/longitude out of range")
        return s

    stops = tuple(stop(d) for d in raw["stops"])
    if not stops:
        raise ConfigError("at least one customer stop is needed")
    if len({s.id for s in stops}) != len(stops):
        raise ConfigError("stop ids must be unique")

    vehicles = []
    for vt in raw["vehicle_types"]:
        count = int(vt.get("count", 1))
        if count < 0 or count > 50:
            raise ConfigError(f"vehicle type {vt['name']}: count must be 0-50")
        fields = {k: vt[k] for k in VEHICLE_FIELDS if k in vt}
        for k in ("L", "W", "H", "max_weight", "speed_kmh"):
            if float(fields.get(k, 1)) <= 0:
                raise ConfigError(f"vehicle type {vt['name']}: {k} must be positive")
        if fields.get("powertrain", "diesel") not in ("diesel", "electric"):
            raise ConfigError(f"vehicle type {vt['name']}: powertrain is diesel or electric")
        for k in ("L", "W", "H"):
            fields[k] = int(fields[k])
        for i in range(count):
            vehicles.append(Vehicle(name=f"{vt['name']}-{len(vehicles) + 1}", **fields))
    if not vehicles:
        raise ConfigError("the fleet is empty")

    catalogue = {}
    for sku, d in raw["catalogue"].items():
        dims = tuple(int(x) for x in d["dims"])
        if len(dims) != 3 or min(dims) <= 0 or float(d["kg"]) < 0:
            raise ConfigError(f"catalogue {sku}: dims need three positive sizes, kg >= 0")
        catalogue[sku] = {"dims": dims, "kg": float(d["kg"]),
                          "fragile": bool(d.get("fragile")), "may_tip": bool(d.get("may_tip", True))}

    costs = {"diesel_per_l": 0.0, "electricity_per_kwh": 0.0, "driver_per_h": 0.0,
             "handling_s_per_box": 25, "road_factor": 1.3,
             **raw.get("costs", {})}
    objective = raw.get("objective", "orders")
    if objective not in ("orders", "volume"):
        raise ConfigError('objective is "orders" or "volume"')
    return Config(str(raw.get("company", "")), str(raw.get("currency", "")), costs,
                  stop(raw["depot"]), stops, tuple(vehicles), catalogue,
                  raw.get("orders", {"generate": {"seed": 1, "fill": 0.85}}), objective)


def box_type(cfg: Config, order_id: str, stop_id: str, sku: str, count: int) -> BoxType:
    if sku not in cfg.catalogue:
        raise ConfigError(f"order {order_id}: unknown sku {sku}")
    c = cfg.catalogue[sku]
    return BoxType(
        id=f"{order_id}/{sku}", dims=c["dims"], count=count,
        upright=(True, True, True) if c["may_tip"] else (False, False, True),
        weight=c["kg"], fragile=c["fragile"], stop=0, order=order_id,
    )


def generate_orders(cfg: Config, seed: int, fill: float) -> tuple[Order, ...]:
    """Random orders to the config's stops, adding orders until their volume
    reaches `fill` times the fleet's volume."""
    rng = random.Random(seed)
    target = fill * sum(v.volume for v in cfg.vehicles)
    skus = sorted(cfg.catalogue)
    orders: list[Order] = []
    while sum(o.volume for o in orders) < target:
        oid = f"o{len(orders) + 1:02d}"
        stop = rng.choice(cfg.stops).id
        types = tuple(box_type(cfg, oid, stop, sku, rng.randint(1, 6))
                      for sku in rng.sample(skus, min(len(skus), rng.randint(1, 3))))
        orders.append(Order(oid, stop, types))
    return tuple(orders)


def listed_orders(cfg: Config, rows: list[dict]) -> tuple[Order, ...]:
    """Orders given explicitly: [{"id", "stop", "items": [{"sku", "count"}]}]."""
    known = {s.id for s in cfg.stops}
    out = []
    for r in rows:
        if r["stop"] not in known:
            raise ConfigError(f"order {r['id']}: unknown stop {r['stop']}")
        types = tuple(box_type(cfg, r["id"], r["stop"], i["sku"], int(i["count"])) for i in r["items"])
        out.append(Order(str(r["id"]), r["stop"], types))
    return tuple(out)


def make_scenario(seed: int | None = None, fill: float | None = None,
                  config: Config | None = None) -> Scenario:
    """The day's orders: listed in the config, or generated (seed and fill
    arguments override the config's own)."""
    cfg = config or load_config()
    spec = cfg.orders_spec
    if "list" in spec and seed is None:
        return Scenario(0, cfg, listed_orders(cfg, spec["list"]))
    gen = spec.get("generate", {})
    seed = gen.get("seed", 1) if seed is None else seed
    fill = gen.get("fill", 0.85) if fill is None else fill
    return Scenario(seed, cfg, generate_orders(cfg, seed, fill))


def with_fleet(cfg: Config, counts: dict[str, int]) -> Config:
    """Same config, different fleet mix: {"evan": 2, "box": 0, ...}."""
    by_type: dict[str, Vehicle] = {}
    for v in cfg.vehicles:
        by_type.setdefault(v.name.rsplit("-", 1)[0], v)
    vehicles = []
    for t, n in counts.items():
        for _ in range(n):
            vehicles.append(replace(by_type[t], name=f"{t}-{len(vehicles) + 1}"))
    return replace(cfg, vehicles=tuple(vehicles))
