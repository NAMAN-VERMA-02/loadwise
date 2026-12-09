"""The checker must catch each kind of broken load. Hand-built loads, so
these tests do not depend on the packer at all."""
from loadwise.constraints import check_load
from loadwise.model import Load, Placed, Rules, Vehicle

TRUCK = Vehicle("t", 100, 100, 100, max_weight=100,
                front_axle_x=-20, rear_axle_x=80, front_axle_max=60, rear_axle_max=80)
RULES = Rules()


def box(x, y, z, l=10, w=10, h=10, **kw):
    return Placed("b", x, y, z, l, w, h, **kw)


def errors(*boxes, vehicle=TRUCK, rules=RULES):
    return check_load(Load(vehicle, list(boxes)), rules)


def test_valid_stack_passes():
    assert errors(box(0, 0, 0), box(0, 0, 10)) == []


def test_overlap_is_caught():
    assert any("overlap" in e for e in errors(box(0, 0, 0), box(5, 5, 5)))


def test_touching_faces_are_not_overlap():
    assert errors(box(0, 0, 0), box(10, 0, 0)) == []


def test_out_of_bounds_is_caught():
    assert any("bounds" in e for e in errors(box(95, 0, 0)))


def test_floating_box_is_caught():
    assert any("floating" in e for e in errors(box(0, 0, 20)))


def test_support_threshold_is_70_percent():
    # top box overhangs: 7 of 10 cm rests on the lower box -> exactly 70%
    assert errors(box(0, 0, 0), box(3, 0, 10)) == []
    # 6 of 10 cm -> 60%, not enough
    assert any("floating" in e for e in errors(box(0, 0, 0), box(4, 0, 10)))


def test_support_from_two_boxes_adds_up():
    # top box half on each of two lower boxes
    assert errors(box(0, 0, 0), box(10, 0, 0), box(5, 0, 10)) == []


def test_nothing_on_fragile():
    assert any("fragile" in e for e in errors(box(0, 0, 0, fragile=True), box(0, 0, 10)))
    assert errors(box(0, 0, 0), box(0, 0, 10, fragile=True)) == []


def test_total_weight_limit():
    heavy = [box(10 * i, 0, 0, weight=30) for i in range(4)]
    assert any("overweight" in e for e in errors(*heavy))


def test_axle_split():
    # 50 kg right on the rear axle: all of it on the rear, none on the front
    v = TRUCK
    front, rear = v.axle_loads(50, 50 * 80)
    assert abs(front) < 1e-9 and abs(rear - 50) < 1e-9
    # 60 kg at the cab wall (x=5): front gets 60 * (80-5)/100 = 45
    front, rear = v.axle_loads(60, 60 * 5)
    assert abs(front - 45) < 1e-9 and abs(rear - 15) < 1e-9


def test_rear_axle_overload_is_caught():
    # 90 kg in total, all near the door: rear axle takes more than 80
    boxes = [box(90, 10 * i, 0, weight=30) for i in range(3)]
    assert any("rear axle" in e for e in errors(*boxes))


def test_lifo_box_in_front_is_caught():
    # stop 2 (unloaded later) sits between the stop-1 box and the door
    assert any("lifo" in e for e in errors(box(0, 0, 0, stop=1), box(10, 0, 0, stop=2)))


def test_lifo_box_on_top_is_caught():
    assert any("lifo" in e for e in errors(box(0, 0, 0, stop=1), box(0, 0, 10, stop=2)))


def test_lifo_correct_order_passes():
    # stop 1 nearer the door, and stop 1 on top of stop 2: both fine
    assert errors(box(0, 0, 0, stop=2), box(10, 0, 0, stop=1), box(0, 0, 10, stop=1)) == []


def test_lifo_side_by_side_passes():
    assert errors(box(0, 0, 0, stop=1), box(0, 10, 0, stop=2)) == []
