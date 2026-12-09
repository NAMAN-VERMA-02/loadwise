"""Distances, visiting order and the energy model."""
from dataclasses import replace
from itertools import permutations

import pytest

from loadwise.fleet import ConfigError, Order, load_config
from loadwise.model import BoxType
from loadwise.routing import Network, best_route, haversine_km, plan_route

CFG = load_config()
NET = Network(CFG)


def order(oid, stop, kg, n=1):
    return Order(oid, stop, (BoxType(f"{oid}/x", (50, 50, 50), n, weight=kg),))


def test_haversine_one_degree_of_latitude():
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.19, abs=0.05)


@pytest.mark.parametrize("stops", [["C01", "C03", "C05", "C07", "C09"], ["C02", "C04", "C06", "C08", "C10", "C12"]])
def test_route_matches_brute_force(stops):
    best = min(NET.tour_km(list(p)) for p in permutations(stops))
    assert NET.tour_km(best_route(set(stops), NET)) == pytest.approx(best, rel=0.02)


def test_heavier_load_costs_more_energy():
    v = CFG.vehicles[0]
    light = plan_route(v, [order("a", "C09", 100)], NET)
    heavy = plan_route(v, [order("a", "C09", 3000)], NET)
    assert heavy.km == pytest.approx(light.km)
    assert heavy.energy > light.energy


def test_energy_matches_hand_calculation():
    v = CFG.vehicles[0]
    r = plan_route(v, [order("a", "C05", 1000)], NET)
    out = NET.km("DEPOT", "C05")
    expected = out * (v.energy_per_km + v.energy_per_tonne_km * 1.0) + out * v.energy_per_km
    assert r.energy == pytest.approx(expected)


def test_small_battery_is_reported():
    van = replace(next(v for v in CFG.vehicles if v.powertrain == "electric"), energy_capacity=1.0)
    assert plan_route(van, [order("a", "C09", 50)], NET).problem == "battery"


def test_bad_config_is_rejected_with_a_reason():
    raw = {"stops": [], "vehicle_types": [], "catalogue": {}, "depot": {"id": "D", "lat": 0, "lon": 0}}
    with pytest.raises(ConfigError, match="stop"):
        load_config(raw)


def test_server_rejects_bad_input_without_planning():
    import json
    import threading
    import urllib.error
    import urllib.request
    from functools import partial
    from http.server import ThreadingHTTPServer

    from loadwise.server import Handler

    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory="."))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/api/plan"
    bad = {"config": {"stops": [], "vehicle_types": [], "catalogue": {}, "depot": {"id": "D", "lat": 0, "lon": 0}}}
    req = urllib.request.Request(url, json.dumps(bad).encode(), {"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 400 and "stop" in json.loads(e.value.read())["error"]
    srv.shutdown()
