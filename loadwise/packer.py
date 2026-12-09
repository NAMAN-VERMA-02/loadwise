"""Single-vehicle packer: maximal spaces + blocks of identical boxes,
wrapped in a multi-start search with ruin-and-recreate.

One construction pass:
  1. Keep a list of *maximal empty spaces* (boxes of free room that may
     overlap each other). At the start it is the whole cargo space.
  2. Take the space nearest the cab (then the floor or the left wall,
     depending on the strategy).
  3. For every box type left, try each allowed rotation and a few ways to
     stack copies of it into a rectangular *block* (a column, a layer, a
     row). Keep blocks that fit the space and pass every rule.
  4. Place the best block in the space's corner, cut it out of every space
     it touches, drop spaces that sit inside other spaces, repeat.

Search on top of that:
  * six greedy passes, one per (block score, space order) strategy;
  * then, until the pass or time budget runs out, either a randomised
    pass (pick among the top few blocks) or a ruin-and-recreate pass:
    keep the first 30-90% of the best load's blocks and rebuild the rest.
The pass with the most packed volume wins.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import permutations

from .model import BoxType, Load, Placed, Rules, Vehicle

Space = tuple[int, int, int, int, int, int]  # x0, y0, z0, x1, y1, z1

# Block scores: "volume" takes the biggest block; "snug" also rewards a block
# that fills the space in its tightest direction, which keeps walls flat.
SCORES = ("volume", "snug", "fit2")
# Space orders. Both start at the cab, which delivery order (LIFO) needs.
SPACE_ORDERS = {
    "wall": lambda s: (s[0], s[2], s[1]),   # cab, then floor up, then across
    "floor": lambda s: (s[0], s[1], s[2]),  # cab, then across, then up
}
STRATEGIES = [(sc, so) for sc in SCORES for so in SPACE_ORDERS]


@dataclass
class PackResult:
    load: Load
    unplaced: dict[str, int]  # type id -> boxes that did not fit
    passes: int = 1

    @property
    def utilization(self) -> float:
        return self.load.utilization


@dataclass(frozen=True)
class _Block:
    t: BoxType
    l: int
    w: int
    h: int
    nx: int
    ny: int
    nz: int

    @property
    def n(self) -> int:
        return self.nx * self.ny * self.nz

    @property
    def size(self) -> tuple[int, int, int]:
        return self.l * self.nx, self.w * self.ny, self.h * self.nz


@dataclass
class _State:
    vehicle: Vehicle
    rules: Rules
    left: dict[str, int]
    spaces: list[Space]
    placed: list[Placed] = field(default_factory=list)
    by_top: dict[int, list[Placed]] = field(default_factory=dict)  # z1 -> boxes
    log: list[tuple[_Block, int, int, int]] = field(default_factory=list)
    weight: float = 0.0
    moment: float = 0.0
    volume: int = 0


@lru_cache(maxsize=None)
def _rotations(dims: tuple[int, int, int], upright: tuple[bool, bool, bool]):
    out = []
    for i, j, k in permutations(range(3)):
        if upright[k]:
            o = (dims[i], dims[j], dims[k])
            if o not in out:
                out.append(o)
    return tuple(out)


@lru_cache(maxsize=200_000)
def _shapes(dims, upright, fragile: bool, n: int, sx: int, sy: int, sz: int):
    """Block shapes (l, w, h, nx, ny, nz) of n boxes that fit sx*sy*sz.

    Three fill orders per rotation: up first (columns), across first
    (layers along the wall), along first (rows toward the door). Cached:
    the same space sizes come up again and again across passes.
    """
    out = []
    for l, w, h in _rotations(dims, upright):
        mx, my, mz = sx // l, sy // w, sz // h
        if not (mx and my and mz):
            continue
        if fragile:
            mz = 1  # nothing may stand on a fragile box, not even its twin
        nz = min(mz, n); ny = min(my, n // nz); a = (min(mx, n // (nz * ny)), ny, nz)
        ny = min(my, n); nz = min(mz, n // ny); b = (min(mx, n // (ny * nz)), ny, nz)
        nx = min(mx, n); ny = min(my, n // nx); c = (nx, ny, min(mz, n // (nx * ny)))
        # (1, 1, 1): a single box, the fallback when weight or axle limits
        # rule out every bigger block
        for nx, ny, nz in (a, b, c, (1, 1, 1)):
            shape = (l, w, h, nx, ny, nz)
            if shape not in out:
                out.append(shape)
    return tuple(out)


def _block_shapes(t: BoxType, n: int, sx: int, sy: int, sz: int) -> list[_Block]:
    return [_Block(t, *s) for s in _shapes(t.dims, t.upright, t.fragile, n, sx, sy, sz)]


def _supported_extent(st: _State, x: int, y: int, z: int) -> tuple[int, int]:
    """How far the flat surface at height z reaches from (x, y): walk along x
    over touching box tops, then along y. A cheap estimate; _rules_ok still
    does the exact check."""
    tops = st.by_top.get(z, ())

    def walk(along_x: bool) -> int:
        pos = x if along_x else y
        while True:
            px, py = (pos, y) if along_x else (x, pos)
            hit = next((p for p in tops if p.x <= px < p.x1 and p.y <= py < p.y1), None)
            if hit is None:
                return pos
            pos = hit.x1 if along_x else hit.y1

    return walk(True) - x, walk(False) - y


def _candidate_blocks(st: _State, t: BoxType, space: Space) -> list[_Block]:
    x, y, z, x1, y1, z1 = space
    n = st.left[t.id]
    if st.rules.check_weight and t.weight and st.vehicle.max_weight != float("inf"):
        n = min(n, int((st.vehicle.max_weight - st.weight) // t.weight))
        if n <= 0:
            return []
    blocks = _block_shapes(t, n, x1 - x, y1 - y, z1 - z)
    if z > 0 and blocks:
        # also offer blocks cut to the supporting surface (plus the overhang
        # the support rule allows), so the room above a small box is usable
        ex, ey = _supported_extent(st, x, y, z)
        slack = 1 / max(st.rules.min_support, 0.5)
        cx, cy = min(x1 - x, int(ex * slack)), min(y1 - y, int(ey * slack))
        if (cx, cy) != (x1 - x, y1 - y) and cx and cy:
            blocks += _block_shapes(t, n, cx, cy, z1 - z)
    return blocks


def _score(blk: _Block, space: Space, how: str, flat: bool) -> tuple:
    """Higher is better. `flat` (set while fragile boxes still wait) breaks
    ties toward low blocks, which leave flat tops for the fragile ones."""
    bl, bw, bh = blk.size
    vol = bl * bw * bh
    if how == "volume":
        return (vol, -bh if flat else 0, -bl)
    sx, sy, sz = space[3] - space[0], space[4] - space[1], space[5] - space[2]
    lo = sorted(((sx - bl) / sx, (sy - bw) / sy, (sz - bh) / sz))
    if how == "snug":
        return (vol * (1 - lo[0]) ** 2,)
    return (-(lo[0] + lo[1]), vol)  # fit2: fill two directions well


def _overlap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def _rules_ok(st: _State, blk: _Block, x: int, y: int, z: int) -> bool:
    """Incremental rule check for one block about to go at (x, y, z)."""
    bl, bw, bh = blk.size
    t, rules, v = blk.t, st.rules, st.vehicle

    if rules.fragile_on_top and t.fragile:
        # the space may lie under an overhanging box; then that box would
        # rest on this one
        for p in st.placed:
            if p.z == z + bh and _overlap(x, x + bl, p.x, p.x1) and _overlap(y, y + bw, p.y, p.y1):
                return False

    if z > 0:
        tops = st.by_top.get(z, ())
        if rules.fragile_on_top:
            for p in tops:
                if p.fragile and _overlap(x, x + bl, p.x, p.x1) and _overlap(y, y + bw, p.y, p.y1):
                    return False
        # every box of the bottom layer must be supported on its own
        need = rules.min_support * blk.l * blk.w
        for ix in range(blk.nx):
            bx = x + ix * blk.l
            for iy in range(blk.ny):
                by = y + iy * blk.w
                area = 0
                for p in tops:
                    area += _overlap(bx, bx + blk.l, p.x, p.x1) * _overlap(by, by + blk.w, p.y, p.y1)
                if area < need:
                    return False

    if rules.check_weight and t.weight:
        w = st.weight + t.weight * blk.n
        if w > v.max_weight:
            return False
        front, rear = v.axle_loads(w, st.moment + t.weight * blk.n * (x + bl / 2))
        if front > v.front_axle_max or rear > v.rear_axle_max:
            return False

    if rules.lifo and t.stop:
        x1, y1, z1 = x + bl, y + bw, z + bh
        for p in st.placed:
            if not p.stop or p.stop == t.stop:
                continue
            yz = _overlap(y, y1, p.y, p.y1) and _overlap(z, z1, p.z, p.z1)
            xy = _overlap(x, x1, p.x, p.x1) and _overlap(y, y1, p.y, p.y1)
            if p.stop > t.stop:  # p comes off later: it must not block us
                if (p.x >= x1 and yz) or (p.z >= z1 and xy):
                    return False
            else:  # we come off later: we must not block p
                if (x >= p.x1 and yz) or (z >= p.z1 and xy):
                    return False
    return True


def _carve(spaces: list[Space], box: Space, min_dim: int) -> list[Space]:
    """Cut a placed block out of the spaces; keep only maximal leftovers."""
    bx0, by0, bz0, bx1, by1, bz1 = box
    out: list[Space] = []
    for s in spaces:
        x0, y0, z0, x1, y1, z1 = s
        if bx0 >= x1 or bx1 <= x0 or by0 >= y1 or by1 <= y0 or bz0 >= z1 or bz1 <= z0:
            out.append(s)
            continue
        if bx0 - x0 >= min_dim:
            out.append((x0, y0, z0, bx0, y1, z1))
        if x1 - bx1 >= min_dim:
            out.append((bx1, y0, z0, x1, y1, z1))
        if by0 - y0 >= min_dim:
            out.append((x0, y0, z0, x1, by0, z1))
        if y1 - by1 >= min_dim:
            out.append((x0, by1, z0, x1, y1, z1))
        if bz0 - z0 >= min_dim:
            out.append((x0, y0, z0, x1, y1, bz0))
        if z1 - bz1 >= min_dim:
            out.append((x0, y0, bz1, x1, y1, z1))
    return _maximal(out)


def _maximal(spaces: list[Space]) -> list[Space]:
    """Drop duplicates and any space that lies inside another one."""
    spaces = sorted(set(spaces), key=lambda s: -(s[3] - s[0]) * (s[4] - s[1]) * (s[5] - s[2]))
    kept: list[Space] = []
    for s in spaces:
        for k in kept:
            if (k[0] <= s[0] and k[1] <= s[1] and k[2] <= s[2]
                    and s[3] <= k[3] and s[4] <= k[4] and s[5] <= k[5]):
                break
        else:
            kept.append(s)
    return kept


def _place(st: _State, blk: _Block, x: int, y: int, z: int, min_dim: int) -> None:
    t = blk.t
    for ix in range(blk.nx):
        for iz in range(blk.nz):
            for iy in range(blk.ny):
                p = Placed(
                    t.id, x + ix * blk.l, y + iy * blk.w, z + iz * blk.h,
                    blk.l, blk.w, blk.h, t.weight, t.fragile, t.stop, t.order,
                    seq=len(st.placed),
                )
                st.placed.append(p)
                st.by_top.setdefault(p.z1, []).append(p)
                st.weight += p.weight
                st.moment += p.weight * (p.x + p.l / 2)
                st.volume += p.volume
    st.left[t.id] -= blk.n
    st.log.append((blk, x, y, z))
    bl, bw, bh = blk.size
    st.spaces = _carve(st.spaces, (x, y, z, x + bl, y + bw, z + bh), min_dim)


def _min_dim(st: _State, by_id: dict[str, BoxType]) -> int:
    live = [min(by_id[i].dims) for i, n in st.left.items() if n > 0]
    return min(live) if live else 0


def _construct(vehicle: Vehicle, types: list[BoxType], rules: Rules, strategy: tuple[str, str],
               rng: random.Random | None, prefix: list | None = None) -> _State:
    """One full construction. `prefix` replays blocks from an earlier load
    (they passed the rules then, in the same order, so they pass again)."""
    score, order = strategy
    space_key = SPACE_ORDERS[order]
    by_id = {t.id: t for t in types}
    st = _State(vehicle, rules, {t.id: t.count for t in types},
                [(0, 0, 0, vehicle.L, vehicle.W, vehicle.H)])
    for blk, x, y, z in prefix or ():
        _place(st, blk, x, y, z, _min_dim(st, by_id))

    while st.spaces:
        live = [by_id[i] for i, n in st.left.items() if n > 0]
        if not live:
            break
        st.spaces.sort(key=space_key)
        space = st.spaces[0]
        x, y, z = space[0], space[1], space[2]
        options = []
        flat = rules.fragile_on_top and any(t.fragile for t in live)
        for t in live:
            for blk in _candidate_blocks(st, t, space):
                # later stops first (they go deepest), sturdy before fragile
                # (fragile boxes then tend to end up on top), then the score
                options.append(((t.stop, not t.fragile) + _score(blk, space, score, flat), blk))
        options.sort(key=lambda o: o[0], reverse=True)
        if rng is not None and len(options) > 1:
            lead = options[0][0][0]
            top = [o for o in options if o[0][0] == lead]
            k = max(1, int(len(top) * rng.uniform(0.02, 0.25)))
            head = options[:k]
            rng.shuffle(head)
            options[:k] = head
        chosen = next((b for _, b in options if _rules_ok(st, b, x, y, z)), None)
        if chosen is None:
            # nothing can go in this corner. Forget the space, but keep the
            # part of it a little further toward the door: a box that is too
            # heavy for the front axle, or lacks support here, may fit there.
            st.spaces.pop(0)
            step = min(min(t.dims) for t in live)
            if space[3] - (x + step) >= step:
                st.spaces = _maximal(st.spaces + [(x + step,) + space[1:]])
            continue
        _place(st, chosen, x, y, z, _min_dim(st, by_id))
    return st


def pack(vehicle: Vehicle, types: list[BoxType], rules: Rules | None = None, *,
         passes: int = 1, time_limit: float | None = None, seed: int = 0) -> PackResult:
    """Pack as much volume as possible into one vehicle.

    passes: constructions to try. 1 = a single greedy pass; up to 6 runs
        every strategy once; more adds random and ruin-and-recreate passes.
    time_limit: stop starting new passes after this many seconds.
    """
    rules = rules or Rules()
    rng = random.Random(seed)
    start = time.perf_counter()
    best: _State | None = None
    best_strategy = STRATEGIES[0]
    total = sum(t.volume * t.count for t in types)
    done = 0
    while done < passes:
        if done < len(STRATEGIES):
            strategy = STRATEGIES[done]
            st = _construct(vehicle, types, rules, strategy, None)
        elif best is not None and best.log and rng.random() < 0.5:
            strategy = best_strategy
            keep = int(len(best.log) * rng.uniform(0.3, 0.9))
            st = _construct(vehicle, types, rules, strategy, rng, best.log[:keep])
        else:
            strategy = rng.choice(STRATEGIES)
            st = _construct(vehicle, types, rules, strategy, rng)
        done += 1
        if best is None or st.volume > best.volume:
            best, best_strategy = st, strategy
        if best.volume == total:
            break  # everything is loaded; nothing left to improve
        if time_limit is not None and time.perf_counter() - start > time_limit:
            break
    assert best is not None
    unplaced = {i: n for i, n in best.left.items() if n > 0}
    return PackResult(Load(vehicle, best.placed), unplaced, done)
