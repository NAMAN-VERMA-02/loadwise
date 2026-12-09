"""Multi-truck loading: one agent per truck, orders handed out by a
contract-net auction, compared with a greedy assign-then-pack baseline.

Contract net, as used here:
  1. The dispatcher announces orders one at a time, biggest first.
  2. Every truck agent answers with a bid. To bid, the agent re-packs its
     own orders plus the new one with the real packer. If any box is left
     over it declines; otherwise its price is
         extra floor length used (as a share of its length)
       + STOP_COST if the order adds a stop the truck did not have.
  3. The cheapest bid wins and the winner keeps that packing.
  4. Repair round: for each order nobody could take, a truck may offer to
     swap it for one of its own smaller orders, if some other truck bids
     for the order it gives up. Shipped volume only goes up.

Because every bid is a real packing, an award is never undone by geometry.
The greedy baseline assigns orders by volume and weight sums first and only
packs afterwards; orders that then do not fit stay behind.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .fleet import Order, Scenario
from .model import Load, Rules, Vehicle
from .packer import PackResult, pack

BID_PASSES = 3
STOP_COST = 0.10
SWAP_TRIES = 3  # smallest own orders a truck offers per stuck order


@dataclass
class Bid:
    truck: str
    order: str
    cost: float | None  # None = declined
    reason: str


class TruckAgent:
    def __init__(self, name: str, vehicle: Vehicle, rules: Rules, seed: int = 0):
        self.name = name
        self.vehicle = vehicle
        self.rules = rules
        self.seed = seed
        self.orders: list[Order] = []
        self.packing: PackResult = pack(vehicle, [], rules)

    def try_pack(self, orders: list[Order]) -> PackResult | None:
        """Pack these orders; None if any box is left over."""
        types = [t for o in orders for t in o.types]
        res = pack(self.vehicle, types, self.rules, passes=BID_PASSES, seed=self.seed)
        return None if res.unplaced else res

    def floor_used(self, res: PackResult) -> float:
        return max((b.x1 for b in res.load.boxes), default=0) / self.vehicle.L

    def stops(self) -> set[int]:
        return {o.stop for o in self.orders}

    def bid(self, order: Order) -> tuple[Bid, PackResult | None]:
        weight = sum(o.weight for o in self.orders) + order.weight
        if weight > self.vehicle.max_weight:
            return Bid(self.name, order.id, None, "over payload"), None
        res = self.try_pack(self.orders + [order])
        if res is None:
            return Bid(self.name, order.id, None, "does not fit"), None
        cost = self.floor_used(res) - self.floor_used(self.packing)
        reason = f"+{cost:.0%} floor"
        if order.stop not in self.stops():
            cost += STOP_COST
            reason += ", new stop"
        return Bid(self.name, order.id, round(cost, 4), reason), res

    def award(self, order: Order, res: PackResult) -> None:
        self.orders.append(order)
        self.packing = res


@dataclass
class Outcome:
    method: str
    loads: dict[str, Load]
    assignment: dict[str, str]  # order id -> truck name
    left: list[str]  # order ids not shipped
    events: list[dict] = field(default_factory=list)
    seconds: float = 0.0


def truck_names(vehicles) -> list[str]:
    return [f"{v.name}-{i + 1}" for i, v in enumerate(vehicles)]


def contract_net(sc: Scenario, rules: Rules | None = None) -> Outcome:
    rules = rules or Rules()
    t0 = time.perf_counter()
    agents = [TruckAgent(n, v, rules, sc.seed) for n, v in zip(truck_names(sc.vehicles), sc.vehicles)]
    events: list[dict] = []
    stuck: list[Order] = []

    for order in sorted(sc.orders, key=lambda o: -o.volume):
        bids = [a.bid(order) for a in agents]
        valid = [(b, res, a) for (b, res), a in zip(bids, agents) if b.cost is not None]
        winner = min(valid, key=lambda v: v[0].cost) if valid else None
        if winner:
            winner[2].award(order, winner[1])
        else:
            stuck.append(order)
        events.append({
            "type": "announce", "order": order.id, "stop": order.stop,
            "volume": order.volume, "weight": order.weight,
            "bids": [b.__dict__ for b, _ in bids],
            "winner": winner[2].name if winner else None,
        })

    for order in sorted(stuck, key=lambda o: -o.volume):
        swap = _find_swap(order, agents)
        if swap:
            taker, taker_res, victim, giver, giver_res = swap
            taker.orders.remove(victim)
            taker.award(order, taker_res)
            giver.award(victim, giver_res)
            stuck.remove(order)
        events.append({
            "type": "swap", "order": order.id, "stop": order.stop,
            "taker": swap[0].name if swap else None,
            "gives_up": swap[2].id if swap else None,
            "to": swap[3].name if swap else None,
        })

    assignment = {o.id: a.name for a in agents for o in a.orders}
    return Outcome("contract-net", {a.name: a.packing.load for a in agents}, assignment,
                   [o.id for o in stuck], events, time.perf_counter() - t0)


def _find_swap(order: Order, agents: list[TruckAgent]):
    """A truck takes `order` and hands one smaller order to another truck."""
    for taker in agents:
        victims = sorted((o for o in taker.orders if o.volume < order.volume), key=lambda o: o.volume)
        for victim in victims[:SWAP_TRIES]:
            rest = [o for o in taker.orders if o is not victim]
            taker_res = taker.try_pack(rest + [order])
            if taker_res is None:
                continue
            for giver in agents:
                if giver is taker:
                    continue
                bid, giver_res = giver.bid(victim)
                if bid.cost is not None:
                    return taker, taker_res, victim, giver, giver_res
    return None


def greedy_assign_then_pack(sc: Scenario, rules: Rules | None = None) -> Outcome:
    """Baseline: first-fit decreasing on volume and weight totals, then pack
    each truck once; orders with any box left over are dropped."""
    rules = rules or Rules()
    t0 = time.perf_counter()
    names = truck_names(sc.vehicles)
    plan: dict[str, list[Order]] = {n: [] for n in names}
    left: list[str] = []
    for order in sorted(sc.orders, key=lambda o: -o.volume):
        for n, v in zip(names, sc.vehicles):
            vol = sum(o.volume for o in plan[n]) + order.volume
            kg = sum(o.weight for o in plan[n]) + order.weight
            if vol <= v.volume and kg <= v.max_weight:
                plan[n].append(order)
                break
        else:
            left.append(order.id)

    loads = {}
    for n, v in zip(names, sc.vehicles):
        orders = plan[n]
        while True:
            types = [t for o in orders for t in o.types]
            res = pack(v, types, rules, passes=BID_PASSES, seed=sc.seed)
            short = {o.id for o in orders for t in o.types if t.id in res.unplaced}
            if not short:
                break
            left += sorted(short)
            orders = [o for o in orders if o.id not in short]
        plan[n] = orders
        loads[n] = res.load
    assignment = {o.id: n for n, os in plan.items() for o in os}
    return Outcome("greedy", loads, assignment, left, [], time.perf_counter() - t0)


def greedy_with_retry(sc: Scenario, rules: Rules | None = None) -> Outcome:
    """Stronger baseline: the greedy plan, then each dropped order is tried
    on every truck in turn with a real packing (first fit, no prices).
    It has the feedback contract-net has, but not the bidding."""
    rules = rules or Rules()
    t0 = time.perf_counter()
    base = greedy_assign_then_pack(sc, rules)
    names = truck_names(sc.vehicles)
    agents = {n: TruckAgent(n, v, rules, sc.seed) for n, v in zip(names, sc.vehicles)}
    by_id = {o.id: o for o in sc.orders}
    for oid, n in base.assignment.items():
        agents[n].orders.append(by_id[oid])
    for n, a in agents.items():
        a.packing = PackResult(base.loads[n], {})
    left = []
    for oid in sorted(base.left, key=lambda i: -by_id[i].volume):
        order = by_id[oid]
        for a in agents.values():
            bid, res = a.bid(order)
            if bid.cost is not None:
                a.award(order, res)
                break
        else:
            left.append(oid)
    assignment = {o.id: a.name for a in agents.values() for o in a.orders}
    return Outcome("greedy+retry", {n: a.packing.load for n, a in agents.items()}, assignment,
                   left, [], time.perf_counter() - t0)
