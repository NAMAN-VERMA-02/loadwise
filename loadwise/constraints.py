"""Brute-force checker for a finished load.

This file is deliberately separate from the packer: the packer checks rules
incrementally while it builds, this module re-checks every pair from
scratch. Tests run both, so a bug in the packer's shortcuts shows up here.
"""
from __future__ import annotations

from .model import Load, Placed, Rules

EPS = 1e-9


def overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def boxes_overlap(a: Placed, b: Placed) -> bool:
    return (
        overlap_1d(a.x, a.x1, b.x, b.x1) > 0
        and overlap_1d(a.y, a.y1, b.y, b.y1) > 0
        and overlap_1d(a.z, a.z1, b.z, b.z1) > 0
    )


def base_overlap(a: Placed, b: Placed) -> float:
    """Floor-plan (x-y) overlap area of two boxes."""
    return overlap_1d(a.x, a.x1, b.x, b.x1) * overlap_1d(a.y, a.y1, b.y, b.y1)


def supporters(box: Placed, boxes: list[Placed]) -> list[Placed]:
    """Boxes whose top face touches this box's base."""
    return [o for o in boxes if o is not box and o.z1 == box.z and base_overlap(box, o) > 0]


def support_ratio(box: Placed, boxes: list[Placed]) -> float:
    if box.z == 0:
        return 1.0
    area = sum(base_overlap(box, o) for o in supporters(box, boxes))
    return area / (box.l * box.w)


def blocks_unloading(blocker: Placed, target: Placed) -> bool:
    """True if `blocker` has to come out before `target` can.

    The door is at x = L, so a box is in the way if it sits between the
    target and the door (fully further along x, overlapping in y-z), or
    rests anywhere on top of the target's floor plan.
    """
    in_front = (
        blocker.x >= target.x1
        and overlap_1d(blocker.y, blocker.y1, target.y, target.y1) > 0
        and overlap_1d(blocker.z, blocker.z1, target.z, target.z1) > 0
    )
    on_top = blocker.z >= target.z1 and base_overlap(blocker, target) > 0
    return in_front or on_top


def check_load(load: Load, rules: Rules) -> list[str]:
    """Return every rule broken by the load; an empty list means valid."""
    v, boxes = load.vehicle, load.boxes
    errors: list[str] = []

    for b in boxes:
        if b.x < 0 or b.y < 0 or b.z < 0 or b.x1 > v.L or b.y1 > v.W or b.z1 > v.H:
            errors.append(f"out of bounds: {b.type_id}#{b.seq}")

    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if boxes_overlap(a, b):
                errors.append(f"overlap: {a.type_id}#{a.seq} and {b.type_id}#{b.seq}")

    for b in boxes:
        ratio = support_ratio(b, boxes)
        if ratio + EPS < rules.min_support:
            errors.append(f"floating: {b.type_id}#{b.seq} only {ratio:.0%} supported")
        if rules.fragile_on_top and any(s.fragile for s in supporters(b, boxes)):
            errors.append(f"on fragile: {b.type_id}#{b.seq}")

    if rules.check_weight:
        total = load.weight
        if total > v.max_weight + EPS:
            errors.append(f"overweight: {total:.0f} > {v.max_weight:.0f}")
        front, rear = load.axle_loads()
        if front > v.front_axle_max + EPS:
            errors.append(f"front axle: {front:.0f} > {v.front_axle_max:.0f}")
        if rear > v.rear_axle_max + EPS:
            errors.append(f"rear axle: {rear:.0f} > {v.rear_axle_max:.0f}")

    if rules.lifo:
        for a in boxes:
            for b in boxes:
                # a is unloaded later than b, so a must not be in b's way
                if a.stop > b.stop > 0 and blocks_unloading(a, b):
                    errors.append(f"lifo: stop {a.stop} box blocks stop {b.stop} box")
    return errors
