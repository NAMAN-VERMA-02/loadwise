# loadwise

[![tests](https://github.com/NAMAN-VERMA-02/loadwise/actions/workflows/tests.yml/badge.svg)](https://github.com/NAMAN-VERMA-02/loadwise/actions/workflows/tests.yml)
[![live demo](https://img.shields.io/badge/live%20demo-open-2ea44f)](https://naman-verma-02.github.io/loadwise/)

Multi-truck 3D load planning. Each truck is an agent that packs its own cargo
space, plans its own route, and bids for customer orders against the other
trucks (contract net). A bid is what the order would really cost that truck:
diesel or electricity for the longer route plus driver time. Everything a
company changes comes from one config file and can be edited in the viewer:
truck types and counts, cargo sizes, payload and axle limits, diesel or
electric, battery or tank, shift length, depot and customer locations, box
shapes and weights, and cost rates.

Every load obeys the rules a real loading dock has:

- **no floating boxes**: at least 70% of every box's base rests on the floor or on other boxes
- **weight**: total payload and the load on each axle stay under their limits
- **fragile on top**: nothing is ever stacked on a fragile box
- **delivery order (LIFO)**: a box for an earlier stop on that truck's route is never blocked by a box for a later stop, either in front of it toward the door or on top of it
- **route limits**: the route fits the van's battery or the truck's tank, and the driver's shift

![Replay viewer, fully loaded](docs/viewer-loaded.jpg)

The single-truck packer is checked against an outside yardstick, the
Bischoff-Ratcliff container loading benchmark (1,500 published instances),
and the multi-agent layer against two greedy baselines.

## How it works

![loadwise pipeline drawn as an engineering drawing: Config → Order pool → Dispatcher → Truck agents → Router → Packer → Checker](docs/pipeline.svg)


```mermaid
flowchart LR
    CFG[Company config<br/>fleet, stops, box shapes, costs] --> O
    O[Order pool<br/>44 orders, 12 stops] --> D[Dispatcher<br/>announces orders,<br/>biggest first]
    D -->|call for bids| A1[Truck agent: BOX-1]
    D -->|call for bids| A2[Truck agent: RIGID-2]
    D -->|call for bids| A3[Truck agent: VAN-3]
    A1 & A2 & A3 -->|"cheap checks first:<br/>payload, room, battery, shift"| R[Router]
    R -->|route order, km, energy, hours| P[Packer]
    P -->|fits in route order?| A1 & A2 & A3
    A1 & A2 & A3 -->|bid = extra energy + driver cost,<br/>or decline with reason| D
    D -->|award cheapest| W[Winner keeps<br/>its new packing]
    D -->|nobody fits| S[Repair round:<br/>deeper packing, then swaps]
    W & S --> C[Checker re-validates<br/>every load from scratch]
```

**1. The packer** ([loadwise/packer.py](loadwise/packer.py)) fills one cargo space.

- It keeps a list of *maximal empty spaces*: boxes of free room that may overlap. At the start there is one, the whole cargo space.
- It takes the space nearest the cab (then the floor or the left wall, depending on the strategy) and tries every box type, every allowed rotation and a few stacking shapes (column, layer, row of identical boxes, or a single box).
- Candidates are ranked: later delivery stops first (they belong deepest), sturdy before fragile (so fragile boxes end up on top), then by a block score.
- The first candidate that passes every rule is placed in the space's corner and cut out of every space it touches; spaces that sit inside other spaces are dropped.
- If nothing fits in a corner (too heavy for the front axle, say, or not enough support), the space is retried a little further toward the door instead of being thrown away.
- Search: six greedy passes (3 block scores × 2 space orders), then randomised passes and *ruin-and-recreate* passes that keep the first 30-90% of the best load and rebuild the rest. The pass with the most packed volume wins. Seeded, so every run is reproducible.

**2. The checker** ([loadwise/constraints.py](loadwise/constraints.py)) re-checks a finished load pair by pair with none of the packer's shortcuts: bounds, overlap, support share per box, boxes resting on fragile ones, payload, axle split, LIFO blocking. Every benchmark run and every test passes its output through it.

**3. Routes** ([loadwise/routing.py](loadwise/routing.py)). Distances are great-circle km times a road factor (1.35 in the demo config). The visiting order is cheapest insertion plus 2-opt, checked against brute force in the tests. Energy per leg is `km × (per_km + per_tonne_km × tonnes on board)`, and the load drops at every stop. Time is driving plus service at each stop plus handling every box twice (loading and unloading). Cost is energy at the config's diesel or electricity price plus driver hours.

**4. The agents** ([loadwise/agents.py](loadwise/agents.py)).

- Before paying for a packing, a truck runs cheap checks: payload, free volume, battery or tank, shift length. Many bids end here (`skipped` in the outcome), which is where most of the solver's time and power is saved.
- Otherwise it re-plans its route with the new stop and re-packs all its orders in that route's delivery order (first stop by the door). If any box is left over it declines and says why.
- Its price is the extra money the order costs: energy for the longer, heavier route plus driver time.
- The cheapest bid wins and the winner keeps that packing and route, so an award never fails later.
- Repair round, for orders nobody took: each truck retries with a deeper packing (12 passes instead of 3), then a truck may swap one of its smaller orders to another truck.

**5. Inputs** ([loadwise/fleet.py](loadwise/fleet.py), [configs/demo_company.json](configs/demo_company.json)). One JSON file per company, validated on load with a reason for every rejection. Orders are either listed in the file or generated for a seed and a fill level. `"objective"` picks what comes first: `"orders"` (serve the most customers; small orders planned first) or `"volume"` (ship the most cubic metres).

**Axle model.** Payload weight `W` with its centre of gravity at `x` splits between the front axle (under the cab, ahead of the cargo box) and the rear axle like a beam on two supports: `rear = W·(x − x_front)/(x_rear − x_front)`, `front = W − rear`. Limits are payload allowances per axle, not legal gross axle weights. A box hanging behind the rear axle lightens the front axle, which the model handles (the check runs after every placement).

## Results

All numbers below are produced by scripts in this repo; the commands are given with each table.

### Single truck: Bischoff-Ratcliff BR1-BR15

`python bench/br_bench.py` runs all 1,500 instances (100 per class) twice: with
this project's support rule (70% of each base) and with full support. The
reference columns are the published per-class means from Parreño et al. (see
Sources). BR instances have no weights, fragility or stops, so only geometry,
rotation flags and support apply.

Mean volume utilisation (%) over 100 instances per class, 30 passes per instance.

| class | loadwise, 70% support | loadwise, 100% support | mean s/instance | H_BR | GA_GB | G_M | GRASP_P |
|---|---|---|---|---|---|---|---|
| BR1 | 90.10 | 89.26 | 0.33 | 83.37 | 86.77 | 89.07 | 93.27 |
| BR2 | 90.20 | 89.11 | 0.45 | 83.57 | 88.12 | 90.43 | 93.38 |
| BR3 | 89.91 | 88.48 | 0.84 | 83.59 | 88.87 | 90.86 | 93.39 |
| BR4 | 89.43 | 87.36 | 1.37 | 84.16 | 88.68 | 90.42 | 93.16 |
| BR5 | 89.27 | 87.22 | 1.46 | 83.89 | 88.78 | 89.57 | 92.89 |
| BR6 | 89.05 | 86.38 | 2.30 | 82.92 | 88.53 | 89.71 | 92.62 |
| BR7 | 88.24 | 84.64 | 3.96 | 82.14 | 88.36 | 88.05 | 91.86 |
| BR8 | 87.86 | 82.52 | 6.61 | 80.10 | 87.52 | 86.13 | 91.02 |
| BR9 | 87.44 | 81.70 | 10.24 | 78.03 | 86.46 | 85.08 | 90.46 |
| BR10 | 87.01 | 81.40 | 42.55 | 76.53 | 85.53 | 84.21 | 89.87 |
| BR11 | 86.43 | 79.98 | 40.51 | 75.08 | 84.82 | 83.98 | 89.36 |
| BR12 | 86.19 | 79.79 | 39.92 | 74.37 | 84.25 | 83.64 | 89.03 |
| BR13 | 85.84 | 78.90 | 20.08 | 73.56 | 83.67 | 83.54 | 88.56 |
| BR14 | 85.18 | 77.49 | 16.26 | 73.37 | 82.99 | 83.25 | 88.46 |
| BR15 | 84.96 | 76.76 | 17.08 | 73.38 | 82.47 | 83.21 | 88.36 |
| **mean BR1-7** | **89.45** | **87.49** | | 83.38 | 88.30 | 89.73 | 92.94 |
| **mean BR1-15** | **87.81** | **83.40** | | 79.20 | 86.39 | 86.74 | 91.05 |

Wall time: 113.9 min. Every load re-checked by loadwise.constraints.check_load (0 violations).

What this says:

- With the 70% rule, the mean over BR1-BR15 is **87.81%**, above Bischoff & Ratcliff's own heuristic (79.20), the Gehring & Bortfeldt GA (86.39) and the Moura & Oliveira GRASP (86.74), and **3.2 points below** Parreño et al.'s GRASP (91.05). That gap is the honest distance to a strong published method.
- The comparison is not like for like. Parreño's GRASP does not require support at all (Fanslau & Bortfeldt, Table 4); Moura & Oliveira's does. Under full support this packer drops to 83.40%, mostly on the strongly heterogeneous classes (BR10-BR15), where flat tops are rare.
- Times are from an 8-core Windows machine shared with other jobs, 6 instances in parallel, so they are an upper bound and not comparable to the papers' machines.

### Fleet: contract net vs. greedy

`python bench/fleet_bench.py --objective orders` (and `--objective volume`)
plans 10 generated days at two load levels for the demo company (a 7.2 m
diesel box truck, a 6.2 m diesel rigid, a 4.2 m electric van, 12 customer
stops). **greedy** assigns orders by volume and weight totals, then routes and
packs, and drops what fails. **greedy+retry** then tries every dropped order
on every truck with a real route and packing (feedback, but no prices).
**contract-net** is the auction above. All three consider orders in the same
order, set by the company's objective, so the difference is the bidding.

**Objective "orders": serve the most customers** (the demo default; small
orders are planned first).

| fill | method | volume shipped | orders shipped | km | INR per m³ shipped | km per m³ | packings | s/day | violations |
|---|---|---|---|---|---|---|---|---|---|
| 0.75 | greedy | 61.8% | 60.8% | 180 | 125 | 3.95 | 5 | 5 | 0 |
| 0.75 | greedy+retry | 80.5% | 86.3% | 251 | 133 | 4.20 | 31 | 109 | 0 |
| 0.75 | contract-net | 78.9% | 90.2% | 290 | 140 | 4.98 | 132 | 71 | 0 |
| 0.90 | greedy | 51.1% | 55.0% | 207 | 140 | 4.66 | 6 | 4 | 0 |
| 0.90 | greedy+retry | 64.7% | 76.4% | 259 | 143 | 4.53 | 41 | 103 | 0 |
| 0.90 | contract-net | 66.5% | 82.9% | 305 | 144 | 5.18 | 181 | 69 | 0 |

**Objective "volume": ship the most cubic metres** (big orders first).

| fill | method | volume shipped | orders shipped | km | INR per m³ shipped | km per m³ | packings | s/day | violations |
|---|---|---|---|---|---|---|---|---|---|
| 0.75 | greedy | 52.4% | 59.0% | 171 | 134 | 4.39 | 5 | 4 | 0 |
| 0.75 | greedy+retry | 84.8% | 82.5% | 248 | 119 | 3.93 | 38 | 74 | 0 |
| 0.75 | contract-net | 86.9% | 74.2% | 250 | 122 | 3.88 | 127 | 122 | 0 |
| 0.90 | greedy | 58.7% | 58.9% | 219 | 118 | 4.19 | 6 | 5 | 0 |
| 0.90 | greedy+retry | 73.0% | 73.9% | 262 | 121 | 4.04 | 45 | 126 | 0 |
| 0.90 | contract-net | 75.1% | 60.4% | 241 | 114 | 3.62 | 186 | 260 | 0 |

What this says:

- **Most customers served:** with the orders objective, contract net serves 90.2% and 82.9% of orders, against 86.3% and 76.4% for greedy+retry, about 4-6 more customers per 100. Under the volume objective it ships the most volume (86.9% and 75.1%) instead.
- **The price is driving.** Serving more, smaller orders means more stops: 290 vs 251 km and 305 vs 259 km per day, and ₹140 vs ₹133 per m³ at the lighter load. Each award is cheapest at that moment, so over a whole day the auction can be myopic on distance.
- Switching objective is a trade, not a free gain: going from volume to orders lifts contract net's orders served from 74% to 90% (75% load) while volume shipped falls from 87% to 79%.
- It is the most expensive to compute: 130-190 packings per day against 30-45. The cheap pre-checks already answer many bids without packing; batching announcements would be the next saving.
- Zero rule violations in all 120 plans, checked by the independent checker.

## The replay viewer

`viewer/` is a react-three-fiber app that replays one planned day: first the
auction (each order announced, every truck's bid sliding to its rank, the
award), then each truck loading box by box with its payload, axle loads, cube
and centre of gravity updating live on the data plate.

**Edit inputs** opens a drawer with the fleet (count, cargo size, payload,
diesel or electric, battery or tank, shift), the box shapes (size, weight,
fragile, may tip; add or remove), the cost rates and the day's order volume.
**Re-plan** sends them to the local planner and replays the new plan.

```powershell
cd viewer; npm install; npm run build; cd ..
```

```powershell
python -m loadwise.server
```

Then open http://127.0.0.1:8765. Without the server the viewer still replays
the last exported plan (`python scripts/export_scenario.py`), and Re-plan runs the same
Python in the browser with Pyodide (that is how the live demo plans); the local server is faster.
The demo company and its orders are synthetic, and the viewer says so.

## Running it

```powershell
python -m pytest
```

```powershell
python bench/br_bench.py
```

```powershell
python bench/fleet_bench.py --objective orders
```

Python 3.12, standard library only for the solver (pytest for tests). The BR
instance files are downloaded on first use into `data/br/` and are not
committed.

## Layout

| path | what |
|---|---|
| `loadwise/model.py` | box types, vehicles, placed boxes, rules |
| `loadwise/packer.py` | single-vehicle packer |
| `loadwise/constraints.py` | independent load checker |
| `loadwise/agents.py` | truck agents, contract net, both baselines |
| `loadwise/fleet.py` | company config loading and validation, order generator |
| `loadwise/routing.py` | distances, route order, energy, time, cost |
| `loadwise/export.py`, `loadwise/server.py` | plan JSON for the viewer, local planner API |
| `configs/` | company configs (the demo one is synthetic) |
| `loadwise/br.py` | BR file reader and downloader |
| `bench/` | BR benchmark, fleet benchmark, published reference numbers |
| `results/` | benchmark output the tables above are copied from |
| `viewer/` | 3D replay |
| `tests/` | checker, packer and agent tests |

## Sources

- E. E. Bischoff and M. S. W. Ratcliff (1995). Issues in the development of approaches to container loading. *Omega* 23(4), 377-390. Classes BR1-BR7: OR-Library, J. E. Beasley, files `thpack1`-`thpack7`, https://people.brunel.ac.uk/~mastjjb/jeb/orlib/thpackinfo.html
- A. P. Davies and E. E. Bischoff (1999). Weight distribution considerations in container loading. *EJOR* 114(3), 509-527. Classes BR8-BR15, taken from https://github.com/kcliu2/CLP-Datasets (`BR/original`); its BR1 and BR7 files match OR-Library `thpack1` and `thpack7` number for number.
- Published per-class results (H_BR, GA_GB, G_M, GRASP_P columns): F. Parreño, R. Alvarez-Valdes, J. F. Oliveira, J. M. Tamarit (2008). A maximal-space algorithm for the container loading problem. *INFORMS Journal on Computing* 20(3), 412-422; table copied from the technical report version, https://www.uv.es/sestio/TechRep/tr03-07.pdf. H_BR is Bischoff & Ratcliff (1995), GA_GB Gehring & Bortfeldt (1997), G_M Moura & Oliveira (2005), GRASP_P Parreño et al.
- Which methods enforce box support: T. Fanslau and A. Bortfeldt (2010), A tree search algorithm for solving the container loading problem, *INFORMS Journal on Computing* 22(2), 222-235, Table 4 (column "C2 resp."); report version https://www.fernuni-hagen.de/wirtschaftswissenschaft/forschung/download/beitraege/db426.pdf

## License

MIT, see [LICENSE](LICENSE).
