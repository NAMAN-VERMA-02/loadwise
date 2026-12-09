"""Multi-truck planning: one agent per truck, orders handed out by a
contract-net auction, compared with two greedy baselines.

Contract net, as used here:
  1. The dispatcher announces orders one at a time, biggest first.
  2. Every truck agent answers with a bid or a declined reason. A bid is
     the extra money the order costs that truck: energy (litres or kWh at
     the config's price) plus driver time for the longer route, the extra
     stop and the extra boxes to handle.
     Before paying for a packing, the agent runs cheap checks: payload,
     free volume, battery or tank, shift length. Only if those pass does it
     re-pack its orders plus the new one with the real packer, in the
     delivery order of its new route (first stop by the door).
  3. The cheapest bid wins and the winner keeps that packing and route.
  4. Repair round: for each order nobody could take, a truck may take it
     if it hands one of its smaller orders to a truck that bids for it.

Because every bid is a real packing and a real route, an award is never
undone later. The greedy baselines assign by volume and weight totals
first and only pack and route afterwards; what then fails stays behind.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from .fleet import Order, Scenario
from .model import BoxType, Load, Rules, Vehicle
from .packer import PackResult, pack
from .routing import Network, Route, plan_route

BID_PASSES = 3
DEEP_PASSES = 12  # repair round only: more search for orders nobody took
SWAP_TRIES = 3  # smallest own orders a truck offers per stuck order


@dataclass
class Bid:
    truck: str
    order: str
    cost: float | None  # None = declined
    reason: str


@dataclass
class Plan:
    """A truck's current commitment: its orders, packing and route."""
    orders: list[Order]
    packing: PackResult
    route: Route


class Counter:
    """How much work a planning run did: a packing is the expensive step."""
    def __init__(self):
        self.packings = 0
        self.skipped = 0  # bids answered by the cheap checks alone


def ranked_types(orders: list[Order], route: Route) -> list[BoxType]:
    """Box types with stop = position on this truck's route (1 = first)."""
    rank = {s: i + 1 for i, s in enumerate(route.stops)}
    return [replace(t, stop=rank[o.stop]) for o in orders for t in o.types]


class TruckAgent:
    def __init__(self, vehicle: Vehicle, net: Network, rules: Rules, seed: int, counter: Counter):
        self.name = vehicle.name
        self.vehicle = vehicle
        self.net = net
        self.rules = rules
        self.seed = seed
        self.counter = counter
        self.plan = Plan([], pack(vehicle, [], rules), Route())

    @property
    def orders(self) -> list[Order]:
        return self.plan.orders

    def try_plan(self, orders: list[Order], passes: int = BID_PASSES) -> tuple[Plan | None, str]:
        """Route and pack these orders; (None, reason) if they do not go."""
        v = self.vehicle
        if sum(o.weight for o in orders) > v.max_weight:
            return None, "over payload"
        if sum(o.volume for o in orders) > v.volume:
            return None, "no room"
        route = plan_route(v, orders, self.net)
        if route.problem:
            return None, route.problem
        self.counter.packings += 1
        res = pack(v, ranked_types(orders, route), self.rules, passes=passes, seed=self.seed)
        if res.unplaced:
            return None, "does not fit"
        return Plan(list(orders), res, route), ""

    def bid(self, order: Order, passes: int = BID_PASSES) -> tuple[Bid, Plan | None]:
        packings = self.counter.packings
        plan, why = self.try_plan(self.orders + [order], passes)
        if self.counter.packings == packings:
            self.counter.skipped += 1
        if plan is None:
            return Bid(self.name, order.id, None, why), None
        extra = plan.route.cost - self.plan.route.cost
        dkm = plan.route.km - self.plan.route.km
        new_stop = order.stop not in self.plan.route.stops
        reason = f"+{dkm:.1f} km" + (", new stop" if new_stop else "")
        return Bid(self.name, order.id, round(extra, 2), reason), plan

    def award(self, plan: Plan) -> None:
        self.plan = plan


@dataclass
class Outcome:
    method: str
    loads: dict[str, Load]
    routes: dict[str, Route]
    assignment: dict[str, str]  # order id -> truck name
    left: list[str]  # order ids not shipped
    events: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    packings: int = 0
    skipped: int = 0


def _agents(sc: Scenario, rules: Rules, counter: Counter) -> list[TruckAgent]:
    net = Network(sc.config)
    return [TruckAgent(v, net, rules, sc.seed, counter) for v in sc.vehicles]


def _outcome(method, agents, left, events, t0, counter) -> Outcome:
    return Outcome(method, {a.name: a.plan.packing.load for a in agents},
                   {a.name: a.plan.route for a in agents},
                   {o.id: a.name for a in agents for o in a.orders}, left, events,
                   time.perf_counter() - t0, counter.packings, counter.skipped)


def _priority(sc: Scenario, order: Order) -> int:
    """Order in which every planner considers orders. Objective "orders":
    smallest first, so many customers fit before big orders take the space.
    Objective "volume": biggest first."""
    return order.volume if sc.config.objective == "orders" else -order.volume


def contract_net(sc: Scenario, rules: Rules | None = None) -> Outcome:
    rules = rules or Rules()
    t0 = time.perf_counter()
    counter = Counter()
    agents = _agents(sc, rules, counter)
    events: list[dict] = []
    stuck: list[Order] = []

    for order in sorted(sc.orders, key=lambda o: _priority(sc, o)):
        bids = [a.bid(order) for a in agents]
        valid = [(b, plan, a) for (b, plan), a in zip(bids, agents) if b.cost is not None]
        winner = min(valid, key=lambda v: v[0].cost) if valid else None
        if winner:
            winner[2].award(winner[1])
        else:
            stuck.append(order)
        events.append({
            "type": "announce", "order": order.id, "stop": order.stop,
            "volume": order.volume, "weight": order.weight,
            "bids": [b.__dict__ for b, _ in bids],
            "winner": winner[2].name if winner else None,
        })

    for order in sorted(stuck, key=lambda o: -o.volume):
        # deeper packing first: the 3-pass bid may have given up too early
        bids = [a.bid(order, DEEP_PASSES) for a in agents]
        valid = [(b, plan, a) for (b, plan), a in zip(bids, agents) if b.cost is not None]
        if valid:
            b, plan, a = min(valid, key=lambda v: v[0].cost)
            a.award(plan)
            stuck.remove(order)
            events.append({"type": "retry", "order": order.id, "stop": order.stop,
                           "volume": order.volume, "weight": order.weight,
                           "bids": [x.__dict__ for x, _ in bids], "winner": a.name})
            continue
        swap = _find_swap(order, agents, sc.config.objective)
        if swap:
            taker, taker_plan, victim, giver, giver_plan = swap
            taker.award(taker_plan)
            giver.award(giver_plan)
            stuck.remove(order)
        events.append({
            "type": "swap", "order": order.id, "stop": order.stop,
            "taker": swap[0].name if swap else None,
            "gives_up": swap[2].id if swap else None,
            "to": swap[3].name if swap else None,
        })

    return _outcome("contract-net", agents, [o.id for o in stuck], events, t0, counter)


def _find_swap(order: Order, agents: list[TruckAgent], objective: str = "volume"):
    """A truck takes `order` and hands one of its orders to another truck.
    Either way one more order ships; for the volume objective the order
    handed over must also be smaller, so volume never drops."""
    for taker in agents:
        victims = sorted((o for o in taker.orders if objective == "orders" or o.volume < order.volume),
                         key=lambda o: o.volume)
        for victim in victims[:SWAP_TRIES]:
            rest = [o for o in taker.orders if o is not victim]
            taker_plan, _ = taker.try_plan(rest + [order])
            if taker_plan is None:
                continue
            for giver in agents:
                if giver is taker:
                    continue
                bid, giver_plan = giver.bid(victim)
                if bid.cost is not None:
                    return taker, taker_plan, victim, giver, giver_plan
    return None


def greedy_assign_then_pack(sc: Scenario, rules: Rules | None = None) -> Outcome:
    """Baseline: first-fit decreasing on volume and weight totals, then
    route and pack each truck; orders that do not fit (any box left over,
    or the route breaks the battery, tank or shift) are dropped, largest
    last-assigned first, until the rest goes."""
    rules = rules or Rules()
    t0 = time.perf_counter()
    counter = Counter()
    agents = _agents(sc, rules, counter)
    plan: dict[str, list[Order]] = {a.name: [] for a in agents}
    left: list[str] = []
    for order in sorted(sc.orders, key=lambda o: _priority(sc, o)):
        for a in agents:
            vol = sum(o.volume for o in plan[a.name]) + order.volume
            kg = sum(o.weight for o in plan[a.name]) + order.weight
            if vol <= a.vehicle.volume and kg <= a.vehicle.max_weight:
                plan[a.name].append(order)
                break
        else:
            left.append(order.id)

    for a in agents:
        orders = plan[a.name]
        while orders:
            route = plan_route(a.vehicle, orders, a.net)
            if route.problem:
                left.append(orders.pop().id)  # drop the lowest-priority order
                continue
            counter.packings += 1
            res = pack(a.vehicle, ranked_types(orders, route), rules, passes=BID_PASSES, seed=sc.seed)
            short = {t.order for t in ranked_types(orders, route) if t.id in res.unplaced}
            if not short:
                a.award(Plan(orders, res, route))
                break
            left += sorted(short)
            orders = [o for o in orders if o.id not in short]
    return _outcome("greedy", agents, left, [], t0, counter)


def greedy_with_retry(sc: Scenario, rules: Rules | None = None) -> Outcome:
    """Stronger baseline: the greedy plan, then each dropped order is tried
    on every truck in turn with a real route and packing (first fit, no
    prices). It has the feedback contract net has, but not the bidding."""
    rules = rules or Rules()
    t0 = time.perf_counter()
    base = greedy_assign_then_pack(sc, rules)
    counter = Counter()
    counter.packings = base.packings
    agents = _agents(sc, rules, counter)
    by_id = {o.id: o for o in sc.orders}
    for a in agents:
        orders = [by_id[i] for i, n in base.assignment.items() if n == a.name]
        if orders:
            a.award(Plan(orders, PackResult(base.loads[a.name], {}), base.routes[a.name]))
    left = []
    for oid in sorted(base.left, key=lambda i: _priority(sc, by_id[i])):
        for a in agents:
            bid, plan = a.bid(by_id[oid], DEEP_PASSES)
            if bid.cost is not None:
                a.award(plan)
                break
        else:
            left.append(oid)
    return _outcome("greedy+retry", agents, left, [], t0, counter)
