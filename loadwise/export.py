"""Plan one day and turn it into the JSON the viewer replays. Shared by
scripts/export_scenario.py (static file) and loadwise.server (live re-plan)."""
from __future__ import annotations

from .agents import Outcome, contract_net, greedy_assign_then_pack, greedy_with_retry
from .constraints import check_load
from .fleet import Config, Scenario, make_scenario
from .model import Rules


def summary(sc: Scenario, out: Outcome) -> dict:
    ok = [o for o in sc.orders if o.id not in out.left]
    routes = out.routes.values()
    return {
        "orders": len(ok),
        "volume": sum(o.volume for o in ok) / sum(o.volume for o in sc.orders),
        "weight": sum(o.weight for o in ok) / sum(o.weight for o in sc.orders),
        "km": sum(r.km for r in routes),
        "hours": sum(r.hours for r in routes),
        "diesel_l": sum(r.energy for n, r in out.routes.items() if _unit(sc, n) == "L"),
        "electric_kwh": sum(r.energy for n, r in out.routes.items() if _unit(sc, n) == "kWh"),
        "cost": sum(r.cost for r in routes),
        "packings": out.packings,
        "seconds": round(out.seconds, 1),
    }


def _unit(sc: Scenario, name: str) -> str:
    return next(v.energy_unit for v in sc.vehicles if v.name == name)


def plan_payload(cfg: Config, seed: int | None = None, fill: float | None = None) -> dict:
    sc = make_scenario(seed, fill, cfg)
    cn = contract_net(sc)
    stop_names = {s.id: s.name for s in cfg.stops}
    trucks = []
    for v in sc.vehicles:
        load, route = cn.loads[v.name], cn.routes[v.name]
        assert check_load(load, Rules()) == [], v.name  # never ship a broken plan
        front, rear = load.axle_loads()
        trucks.append({
            "name": v.name,
            "vehicle": {k: getattr(v, k) for k in (
                "name", "L", "W", "H", "max_weight", "front_axle_x", "rear_axle_x",
                "front_axle_max", "rear_axle_max", "powertrain", "energy_capacity", "max_shift_h")},
            "unit": v.energy_unit,
            "utilization": load.utilization,
            "weight": load.weight,
            "front_axle": front,
            "rear_axle": rear,
            "route": {"stops": route.stops, "km": route.km, "drive_h": route.drive_h,
                      "work_h": route.work_h, "energy": route.energy, "cost": route.cost},
            "boxes": [{
                "x": b.x, "y": b.y, "z": b.z, "l": b.l, "w": b.w, "h": b.h,
                "order": b.order, "stop": b.stop, "fragile": b.fragile,
                "weight": b.weight, "sku": b.type_id.split("/")[1],
            } for b in load.boxes],
        })
    return {
        "meta": {"seed": sc.seed, "fill": round(sc.fill, 3), "company": cfg.company,
                 "currency": cfg.currency, "synthetic": True, "seconds": round(cn.seconds, 1),
                 "stops": max([len(t["route"]["stops"]) for t in trucks] + [1])},
        "depot": cfg.depot.__dict__,
        "places": [s.__dict__ for s in cfg.stops],
        "trucks": trucks,
        "orders": [{"id": o.id, "stop": o.stop, "stop_name": stop_names[o.stop],
                    "volume": o.volume, "weight": o.weight, "boxes": o.boxes,
                    "truck": cn.assignment.get(o.id)} for o in sc.orders],
        "events": cn.events,
        "compare": {
            "greedy": summary(sc, greedy_assign_then_pack(sc)),
            "greedy+retry": summary(sc, greedy_with_retry(sc)),
            "contract-net": summary(sc, cn),
        },
    }
