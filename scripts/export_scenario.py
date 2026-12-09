"""Plan one day from a company config and write viewer/public/scenario.json.

    python scripts/export_scenario.py                       # demo config
    python scripts/export_scenario.py --config my_company.json --seed 4 --fill 0.9
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loadwise.export import plan_payload  # noqa: E402
from loadwise.fleet import load_config  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None, help="company config JSON (default: the demo)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--fill", type=float, default=None)
    ap.add_argument("--out", default=str(ROOT / "viewer" / "public" / "scenario.json"))
    args = ap.parse_args()

    cfg = load_config(args.config)
    data = plan_payload(cfg, args.seed, args.fill)
    raw = json.loads(Path(args.config).read_text()) if args.config else json.loads(
        (ROOT / "configs" / "demo_company.json").read_text())
    data["config"] = raw  # the viewer's input editor starts from this
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, indent=1))
    print(f"wrote {args.out}")
    for k, v in data["compare"].items():
        print(f"  {k:13} volume {v['volume']:.1%}  {v['km']:.0f} km  cost {v['cost']:.0f}  "
              f"packings {v['packings']}  {v['seconds']}s")


if __name__ == "__main__":
    main()
