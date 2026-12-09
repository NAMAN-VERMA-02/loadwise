"""Fleet-level guarantees for both assignment methods."""
from collections import Counter

import pytest

from loadwise.agents import contract_net, greedy_assign_then_pack, greedy_with_retry
from loadwise.constraints import check_load
from loadwise.fleet import make_scenario
from loadwise.model import Rules

SMALL = dict(fleet=("van", "van"), stops=5, fill=0.8)


@pytest.fixture(scope="module", params=[1, 2])
def outcomes(request):
    sc = make_scenario(request.param, **SMALL)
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
