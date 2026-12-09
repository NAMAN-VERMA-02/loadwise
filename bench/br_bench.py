"""Run the single-vehicle packer on the Bischoff-Ratcliff classes BR1-BR15
(100 instances each) and compare mean volume utilisation per class with
published heuristics.

    python bench/br_bench.py                 # all 1500 instances, ~15 min on 8 cores
    python bench/br_bench.py --per-class 10  # quick look

Writes results/br_instances.csv (one row per instance and support rule) and
results/br_summary.md (the table the README quotes).
Instance files are downloaded once into data/br/ (see loadwise/br.py).
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loadwise.br import download, parse  # noqa: E402
from loadwise.constraints import check_load  # noqa: E402
from loadwise.model import Rules  # noqa: E402
from loadwise.packer import pack  # noqa: E402

PASSES = 30
SUPPORTS = (0.7, 1.0)  # the project's rule, and full support like the C2 methods


def run_one(job):
    cls, idx, support, vehicle, types = job
    rules = Rules(min_support=support, lifo=False, fragile_on_top=False, check_weight=False)
    t0 = time.perf_counter()
    res = pack(vehicle, types, rules, passes=PASSES, seed=idx)
    secs = time.perf_counter() - t0
    errors = check_load(res.load, rules)
    if errors:  # a broken load must never be counted
        raise AssertionError(f"BR{cls} #{idx}: {errors[:3]}")
    return cls, idx, support, res.utilization, secs, len(res.load.boxes)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=100)
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()

    jobs = []
    for cls in range(1, 16):
        problems = parse(download(cls, ROOT / "data" / "br").read_text())
        for idx, (vehicle, types) in enumerate(problems[:args.per_class], start=1):
            for support in SUPPORTS:
                jobs.append((cls, idx, support, vehicle, types))

    t0 = time.perf_counter()
    with Pool(args.workers) as pool:
        rows = []
        for i, row in enumerate(pool.imap_unordered(run_one, jobs, chunksize=2), 1):
            rows.append(row)
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} done, {time.perf_counter() - t0:.0f}s", flush=True)
    rows.sort()

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    with open(out / "br_instances.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["class", "instance", "min_support", "utilization", "seconds", "boxes"])
        for cls, idx, sup, util, secs, n in rows:
            w.writerow([f"BR{cls}", idx, sup, f"{util:.5f}", f"{secs:.3f}", n])

    write_summary(rows, out / "br_summary.md", args.per_class, time.perf_counter() - t0)
    print((out / "br_summary.md").read_text())


def write_summary(rows, path: Path, per_class: int, wall: float) -> None:
    published = {r["class"]: r for r in csv.DictReader(open(ROOT / "bench" / "published.csv"))}

    def mean(xs):
        return sum(xs) / len(xs)

    lines = [
        f"Mean volume utilisation (%) over {per_class} instances per class, "
        f"{PASSES} passes per instance.",
        "",
        "| class | loadwise, 70% support | loadwise, 100% support | mean s/instance "
        "| H_BR | GA_GB | G_M | GRASP_P |",
        "|---|---|---|---|---|---|---|---|",
    ]
    cols = {s: [] for s in SUPPORTS}
    pub_cols = {k: [] for k in ("H_BR", "GA_GB", "G_M", "GRASP_P")}
    for cls in range(1, 16):
        ours = {s: [r[3] for r in rows if r[0] == cls and r[2] == s] for s in SUPPORTS}
        secs = [r[4] for r in rows if r[0] == cls]
        p = published[f"BR{cls}"]
        for s in SUPPORTS:
            cols[s].append(100 * mean(ours[s]))
        for k in pub_cols:
            pub_cols[k].append(float(p[k]))
        lines.append(
            f"| BR{cls} | {100 * mean(ours[0.7]):.2f} | {100 * mean(ours[1.0]):.2f} | "
            f"{mean(secs):.2f} | {p['H_BR']} | {p['GA_GB']} | {p['G_M']} | {p['GRASP_P']} |"
        )
    for label, sl in (("mean BR1-7", slice(0, 7)), ("mean BR1-15", slice(0, 15))):
        lines.append(
            f"| **{label}** | **{mean(cols[0.7][sl]):.2f}** | **{mean(cols[1.0][sl]):.2f}** | | "
            + " | ".join(f"{mean(pub_cols[k][sl]):.2f}" for k in pub_cols) + " |"
        )
    lines += ["", f"Wall time: {wall / 60:.1f} min. Every load re-checked by "
              "loadwise.constraints.check_load (0 violations)."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
