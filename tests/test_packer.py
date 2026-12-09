"""Packer output must always pass the independent checker, and the packer
must actually use the room it has."""
from dataclasses import replace

import pytest

from loadwise.br import parse
from loadwise.constraints import check_load
from loadwise.fleet import make_scenario
from loadwise.model import BoxType, Rules, Vehicle
from loadwise.packer import pack


def boxes_in(order_types):
    return sum(t.count for t in order_types)


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("truck", [1, 2])
def test_generated_loads_pass_every_rule(seed, truck):
    sc = make_scenario(seed)
    # give each order its own stop number so LIFO has something to enforce
    types = [replace(t, stop=i % 6 + 1) for i, o in enumerate(sc.orders) for t in o.types]
    rules = Rules()
    res = pack(sc.vehicles[truck], types, rules, passes=3, seed=seed)
    assert check_load(res.load, rules) == []
    assert res.load.boxes, "packed nothing"
    # every box is either loaded or reported as left over
    assert len(res.load.boxes) + sum(res.unplaced.values()) == boxes_in(types)


def test_identical_cubes_fill_exactly():
    v = Vehicle("cube", 40, 40, 40)
    res = pack(v, [BoxType("c", (10, 10, 10), 64)], Rules(check_weight=False))
    assert res.utilization == 1.0 and not res.unplaced


def test_rotation_flags_are_respected():
    # the 30-long side may not point up, so this box cannot fit a 20-high space
    v = Vehicle("flat", 100, 100, 20)
    t = BoxType("b", (10, 10, 30), 1, upright=(True, True, False))
    res = pack(v, [t], Rules(check_weight=False))
    assert res.load.boxes and res.load.boxes[0].h != 30
    t_strict = BoxType("b", (30, 30, 30), 1, upright=(False, False, True))
    assert not pack(v, [t_strict], Rules(check_weight=False)).load.boxes


def test_weight_limit_leaves_boxes_behind():
    v = Vehicle("small", 100, 100, 100, max_weight=50)
    res = pack(v, [BoxType("h", (10, 10, 10), 10, weight=10)], Rules())
    assert len(res.load.boxes) == 5 and res.unplaced == {"h": 5}


def test_axle_limit_moves_weight_toward_the_middle():
    # the front axle can take almost nothing, so heavy boxes must not all
    # sit against the cab wall even though the packer starts there
    v = Vehicle("t", 200, 50, 50, front_axle_x=-50, rear_axle_x=150,
                front_axle_max=20, rear_axle_max=1000)
    res = pack(v, [BoxType("h", (50, 50, 50), 4, weight=40)], Rules(), passes=6)
    assert check_load(res.load, Rules()) == []
    front, _ = res.load.axle_loads()
    assert front <= 20


def test_fragile_boxes_end_up_on_top_or_alone():
    v = Vehicle("t", 60, 60, 60)
    types = [BoxType("glass", (30, 30, 30), 4, fragile=True), BoxType("c", (30, 30, 30), 4)]
    res = pack(v, types, Rules(check_weight=False), passes=6)
    assert check_load(res.load, Rules(check_weight=False)) == []
    assert len(res.load.boxes) == 8  # only fits if every glass box is in the top layer
    assert all(b.z == 30 for b in res.load.boxes if b.fragile)


def test_first_stop_goes_near_the_door():
    v = Vehicle("t", 40, 10, 10)
    types = [BoxType(f"s{s}", (10, 10, 10), 1, stop=s) for s in (1, 2, 3, 4)]
    res = pack(v, types, Rules(check_weight=False))
    xs = {b.stop: b.x for b in res.load.boxes}
    assert xs == {4: 0, 3: 10, 2: 20, 1: 30}


def test_parse_br_format():
    text = """1
     1 2502505
     587 233 220
     2
     1 108 0 76 0 30 1 40
     2 110 0 43 1 25 1 33"""
    (vehicle, types), = parse(text)
    assert (vehicle.L, vehicle.W, vehicle.H) == (587, 233, 220)
    assert types[0].dims == (108, 76, 30) and types[0].count == 40
    assert types[0].upright == (False, False, True)
    assert all(o[2] == 30 for o in types[0].orientations())
