"""Run one generated fleet day through the contract net (and both baselines
for the comparison strip) and write viewer/public/scenario.json.

    python scripts/export_scenario.py --seed 1 --fill 0.85
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loadwise.agents import contract_net, greedy_assign_then_pack, greedy_with_retry  # noqa: E402
from loadwise.constraints import check_load  # noqa: E402
from loadwise.fleet import make_scenario  # noqa: E402
from loadwise.model import Rules  # noqa: E402


def shipped(sc, out) -> dict:
    ok = [o for o in sc.orders if o.id not in out.left]
    return {
        "orders": len(ok),
        "volume": sum(o.volume for o in ok) / sum(o.volume for o in sc.orders),
        "weight": sum(o.weight for o in ok) / sum(o.weight for o in sc.orders),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fill", type=float, default=0.85)
    ap.add_argument("--out", default=str(ROOT / "viewer" / "public" / "scenario.json"))
    args = ap.parse_args()

    sc = make_scenario(args.seed, fill=args.fill)
    cn = contract_net(sc)
    trucks = []
    for name, load in cn.loads.items():
        assert check_load(load, Rules()) == [], name
        v = load.vehicle
        front, rear = load.axle_loads()
        trucks.append({
            "name": name,
            "vehicle": {k: getattr(v, k) for k in (
                "name", "L", "W", "H", "max_weight", "front_axle_x", "rear_axle_x",
                "front_axle_max", "rear_axle_max")},
            "utilization": load.utilization,
            "weight": load.weight,
            "front_axle": front,
            "rear_axle": rear,
            "boxes": [{
                "x": b.x, "y": b.y, "z": b.z, "l": b.l, "w": b.w, "h": b.h,
                "order": b.order, "stop": b.stop, "fragile": b.fragile,
                "weight": b.weight, "sku": b.type_id.split("/")[1],
            } for b in load.boxes],
        })
    data = {
        "meta": {"seed": sc.seed, "fill": args.fill, "stops": max(o.stop for o in sc.orders),
                 "synthetic": True, "seconds": round(cn.seconds, 1)},
        "trucks": trucks,
        "orders": [{"id": o.id, "stop": o.stop, "volume": o.volume, "weight": o.weight,
                    "boxes": o.boxes, "truck": cn.assignment.get(o.id)} for o in sc.orders],
        "events": cn.events,
        "compare": {
            "greedy": shipped(sc, greedy_assign_then_pack(sc)),
            "greedy+retry": shipped(sc, greedy_with_retry(sc)),
            "contract-net": shipped(sc, cn),
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, indent=1))
    print(f"wrote {args.out}: {len(sc.orders)} orders, "
          f"{sum(len(t['boxes']) for t in trucks)} boxes loaded, compare={data['compare']}")


if __name__ == "__main__":
    main()
