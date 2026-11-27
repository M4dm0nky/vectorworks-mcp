"""dimension_plan is pure; vwlib is loaded with a fake vs like test_drawing does."""
import math
import types

import pytest

from vwmcp import vwlib


def load(fake_vs):
    mod = types.ModuleType("vwlib_live")
    mod.vs = fake_vs
    exec(open(vwlib.__file__, encoding="utf-8").read(), mod.__dict__)
    return mod


def lamp(x, y, label):
    return {"x": x, "y": y, "label": label}


LAMPS = [lamp(1.0, 5.1, "101"), lamp(3.0, 4.9, "102"), lamp(-2.0, 5.0, "103")]


def test_from_start_measures_from_the_left_end_and_stacks(fake_vs):
    m = load(fake_vs)
    out = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], LAMPS, "from_start", offset=0.5, stack=0.2)
    assert out["zero"] == [-4.0, 5.0]
    dims = out["dims"]
    assert [d["label"] for d in dims] == ["103", "101", "102"]        # by distance along the axis
    assert [round(d["length"], 6) for d in dims] == [2.0, 5.0, 7.0]
    assert [d["offset"] for d in dims] == [0.5, 0.7, 0.9]
    assert dims[0]["p1"] == [-4.0, 5.0] and [round(v, 6) for v in dims[0]["p2"]] == [-2.0, 5.0]


def test_right_side_swaps_the_zero_point(fake_vs):
    m = load(fake_vs)
    out = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], LAMPS, "from_start", side="right")
    assert out["zero"] == [4.0, 5.0]
    assert [d["label"] for d in out["dims"]] == ["102", "101", "103"]
    assert [round(d["length"], 6) for d in out["dims"]] == [1.0, 3.0, 6.0]


def test_axis_given_backwards_is_normalised_by_x(fake_vs):
    m = load(fake_vs)
    out = m.dimension_plan([4.0, 5.0], [-4.0, 5.0], LAMPS, "from_start")
    assert out["zero"] == [-4.0, 5.0]


def test_from_center_splits_both_sides_and_skips_a_lamp_on_the_axis(fake_vs):
    m = load(fake_vs)
    lamps = LAMPS + [lamp(0.0, 5.0, "104")]
    out = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], lamps, "from_center", offset=0.5, stack=0.2)
    assert out["zero"] == [0.0, 5.0]
    left = [d for d in out["dims"] if d["p2"][0] < 0]
    right = [d for d in out["dims"] if d["p2"][0] > 0]
    assert [d["label"] for d in left] == ["103"] and left[0]["offset"] == 0.5
    assert [d["label"] for d in right] == ["101", "102"] and [d["offset"] for d in right] == [0.5, 0.7]
    assert all(d["p1"] == [0.0, 5.0] for d in out["dims"])
    assert "104" not in [d["label"] for d in out["dims"]]


def test_from_center_rejects_an_axis_parallel_to_the_centre_line(fake_vs):
    m = load(fake_vs)
    with pytest.raises(ValueError, match="parallel"):
        m.dimension_plan([2.0, 0.0], [2.0, 8.0], [lamp(2.0, 1.0, "1")], "from_center")


def test_chain_runs_from_the_start_through_each_lamp(fake_vs):
    m = load(fake_vs)
    out = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], LAMPS, "chain", offset=0.5)
    dims = out["dims"]
    assert [d["label"] for d in dims] == ["103", "101", "102"]
    assert [round(d["length"], 6) for d in dims] == [2.0, 3.0, 2.0]
    assert all(d["offset"] == 0.5 for d in dims)
    assert dims[1]["p1"] == dims[0]["p2"]


def test_rotated_axis_projects_lamps_onto_it(fake_vs):
    m = load(fake_vs)
    a, b = [0.0, 0.0], [4.0, 4.0]                       # 45 degrees
    out = m.dimension_plan(a, b, [lamp(2.0, 2.2, "7")], "from_start")
    d = out["dims"][0]
    assert math.isclose(d["length"], math.hypot(2.1, 2.1), rel_tol=1e-9)
    assert [round(v, 6) for v in d["p2"]] == [2.1, 2.1]


def test_bad_inputs(fake_vs):
    m = load(fake_vs)
    with pytest.raises(ValueError):
        m.dimension_plan([0, 0], [0, 0], LAMPS, "chain")
    with pytest.raises(ValueError):
        m.dimension_plan([0, 0], [1, 0], LAMPS, "sideways")
