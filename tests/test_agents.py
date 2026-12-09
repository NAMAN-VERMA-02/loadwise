"""Fleet-level guarantees for both assignment methods."""
from collections import Counter

import pytest

from loadwise.agents import contract_net, greedy_assign_then_pack, greedy_with_retry
from loadwise.constraints import check_load
from loadwise.fleet import load_config, make_scenario, with_fleet
from loadwise.model import Rules

SMALL = with_fleet(load_config(), {"evan": 2})


@pytest.fixture(scope="module", params=[1, 2])
def outcomes(request):
    sc = make_scenario(request.param, fill=0.8, config=SMALL)
    return sc, contract_net(sc), greedy_assign_then_pack(sc), greedy_with_retry(sc)


def test_every_load_passes_the_checker(outcomes):
    _, *results = outcomes
    for out in results:
        for load in out.loads.values():
            assert check_load(load, Rules()) == []


def test_orders_are_whole_and_on_one_truck(outcomes):
    sc, *results = outcomes
    for out in results:
        assert set(out.assignment) | set(out.left) == {o.id for o in sc.orders}
        assert not set(out.assignment) & set(out.left)
        for order in sc.orders:
            per_truck = Counter(b.order for load in out.loads.values() for b in load.boxes
                                if b.order == order.id)
            if order.id in out.assignment:
                load = out.loads[out.assignment[order.id]]
                assert sum(1 for b in load.boxes if b.order == order.id) == order.boxes
            else:
                assert not per_truck, f"{order.id} left behind but partly loaded"


def test_every_announcement_is_logged_with_one_bid_per_truck(outcomes):
    sc, cn, *_ = outcomes
    announces = [e for e in cn.events if e["type"] == "announce"]
    assert len(announces) == len(sc.orders)
    for e in announces:
        assert len(e["bids"]) == len(sc.vehicles)
        if e["winner"]:
            cheapest = min(b["cost"] for b in e["bids"] if b["cost"] is not None)
            assert next(b for b in e["bids"] if b["truck"] == e["winner"])["cost"] == cheapest


def test_lifo_follows_each_trucks_route(outcomes):
    sc, cn, *_ = outcomes
    by_id = {o.id: o for o in sc.orders}
    for name, route in cn.routes.items():
        for b in cn.loads[name].boxes:
            assert route.stops[b.stop - 1] == by_id[b.order].stop


def test_routes_respect_battery_and_shift(outcomes):
    sc, *results = outcomes
    for out in results:
        for name, route in out.routes.items():
            v = next(v for v in sc.vehicles if v.name == name)
            assert route.energy <= v.energy_capacity and route.hours <= v.max_shift_h


def test_cheap_checks_save_packings(outcomes):
    _, cn, *_ = outcomes
    assert cn.skipped > 0


def test_orders_objective_auctions_small_orders_first():
    sc = make_scenario(1, fill=0.8, config=SMALL)
    assert sc.config.objective == "orders"
    vols = [e["volume"] for e in contract_net(sc).events if e["type"] == "announce"]
    assert vols == sorted(vols)


def test_unknown_objective_is_rejected():
    import json

    import pytest

    from loadwise.fleet import DEMO_CONFIG, ConfigError
    raw = json.loads(DEMO_CONFIG.read_text())
    raw["objective"] = "profit"
    with pytest.raises(ConfigError, match="objective"):
        load_config(raw)
