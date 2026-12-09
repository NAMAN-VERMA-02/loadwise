"""Contract-net bidding vs. two greedy baselines on generated days for the
demo company (configs/demo_company.json: one 7.2 m box truck and one 6.2 m
rigid on diesel, one electric 4.2 m van, 12 customer stops).

    python bench/fleet_bench.py              # 10 seeds x 2 fill levels
    python bench/fleet_bench.py --seeds 2    # quick look

Writes results/fleet_runs.csv and results/fleet_summary.md.
"""
from __future__ import annotations

import argparse
import csv
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loadwise.agents import contract_net, greedy_assign_then_pack, greedy_with_retry  # noqa: E402
from loadwise.constraints import check_load  # noqa: E402
from loadwise.export import summary  # noqa: E402
from loadwise.fleet import make_scenario  # noqa: E402
from loadwise.model import Rules  # noqa: E402

FILLS = (0.75, 0.90)
METHODS = (greedy_assign_then_pack, greedy_with_retry, contract_net)


def run_one(job):
    seed, fill, method = job
    sc = make_scenario(seed, fill)
    out = method(sc)
    row = {"seed": seed, "fill": fill, "method": out.method, **summary(sc, out)}
    row["violations"] = sum(len(check_load(load, Rules())) for load in out.loads.values())
    shipped_m3 = row["volume"] * sum(o.volume for o in sc.orders) / 1e6
    row["cost_per_m3"] = row["cost"] / shipped_m3
    row["km_per_m3"] = row["km"] / shipped_m3
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    jobs = [(s, f, m) for f in FILLS for s in range(1, args.seeds + 1) for m in METHODS]
    with Pool(args.workers) as pool:
        rows = pool.map(run_one, jobs, chunksize=1)

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    with open(out / "fleet_runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in r.items()})

    lines = [
        f"{args.seeds} generated days per fill level (fill = order volume / fleet volume), "
        "demo company config. Means over days; money in INR at the config's rates.",
        "",
        "| fill | method | volume shipped | orders shipped | km | INR per m³ shipped "
        "| km per m³ | packings | s/day | violations |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for fill in FILLS:
        for m in ("greedy", "greedy+retry", "contract-net"):
            rs = [r for r in rows if r["fill"] == fill and r["method"] == m]

            def mean(k):
                return sum(r[k] for r in rs) / len(rs)

            n_orders = [len(make_scenario(r["seed"], fill).orders) for r in rs]
            orders = sum(r["orders"] for r in rs) / sum(n_orders)
            lines.append(
                f"| {fill:.2f} | {m} | {mean('volume'):.1%} | {orders:.1%} | {mean('km'):.0f} | "
                f"{mean('cost_per_m3'):.0f} | {mean('km_per_m3'):.2f} | {mean('packings'):.0f} | "
                f"{mean('seconds'):.0f} | {sum(r['violations'] for r in rs)} |"
            )
    (out / "fleet_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
