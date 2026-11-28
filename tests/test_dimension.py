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
    left = [d for d in out["dims"] if d["p1"][0] < 0]
    right = [d for d in out["dims"] if d["p2"][0] > 0]
    assert [d["label"] for d in left] == ["103"] and left[0]["offset"] == 0.5
    assert [d["label"] for d in right] == ["101", "102"] and [d["offset"] for d in right] == [0.5, 0.7]
    assert left[0]["p1"] == [-2.0, 5.0] and left[0]["p2"] == [0.0, 5.0]     # runs along the axis
    assert all(d["p1"][0] < d["p2"][0] for d in out["dims"])
    assert all(d["p1"] == [0.0, 5.0] for d in right)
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


def test_every_dimension_runs_along_the_truss_direction(fake_vs):
    m = load(fake_vs)
    for mode in ("from_start", "from_center", "chain"):
        for side in ("left", "right"):
            out = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], LAMPS, mode, side=side)
            sign = 1 if side == "left" else -1
            assert all(sign * (d["p2"][0] - d["p1"][0]) > 0 for d in out["dims"]), (mode, side)


def test_zero_length_dimensions_are_skipped(fake_vs):
    m = load(fake_vs)
    twins = [lamp(1.0, 5.0, "1"), lamp(1.0, 5.4, "2"), lamp(-4.0, 5.0, "3"), lamp(3.0, 5.0, "4")]
    chain = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], twins, "chain")["dims"]
    assert [d["label"] for d in chain] == ["1", "4"]          # 3 at the start, 2 on the foot point of 1
    start = m.dimension_plan([-4.0, 5.0], [4.0, 5.0], twins, "from_start", stack=0.2)["dims"]
    assert [d["label"] for d in start] == ["1", "2", "4"] and all(d["length"] > 0 for d in start)
    assert [d["offset"] for d in start] == [0.5, 0.7, 0.9]     # stacking follows drawn dims only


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


class DimDoc:
    """Fake vs for dimension_position: one truss run (two TrussItem pieces),
    one position object, lamps, layers/classes, LinearDim calls recorded."""

    def __init__(self, vs):
        self.vs = vs
        self.dims = []
        self.deleted, self.deleted_classes, self.fail_on = [], [], None
        self.objects = {}
        self.active_layer, self.active_class = "Lampen", "Keine"
        self.classes = ["Keine", "Bemaßung-alt"]
        self.next = 10
        v = vs
        v.GetFName = lambda: "Plot.vwx"
        v.ForEachObject = self._for_each
        v.GetTypeN = lambda h: self.objects[h]["type"]
        v.GetParametricRecord = lambda h: ("rec", self.objects[h].get("pio", ""))
        v.GetName = lambda rec: rec[1] if isinstance(rec, tuple) else ""
        v.GetRField = lambda h, rec, f: str(self.objects[h]["fields"].get(f, ""))
        v.GetSymLoc3D = lambda h: tuple(self.objects[h]["xyz"])
        v.GetSymRot = lambda h: self.objects[h].get("rot", 0.0)
        v.GetUnits = lambda: (0, 0, 0, 0.0254, "m", "m2")  # document units per inch: metres
        v.GetLName = lambda lh: lh
        v.GetLayer = lambda h: self.objects[h]["layer"]
        v.GetLayerByName = lambda name: name if name in ("Lampen", "Truss") else 0
        v.ActLayer = lambda: self.active_layer
        v.Layer = lambda name: setattr(self, "active_layer", name)
        v.ActiveClass = lambda: self.active_class
        v.NameClass = self._name_class
        v.ClassNum = lambda: len(self.classes)
        v.ClassList = lambda i: self.classes[i - 1]
        v.LinearDim = self._linear_dim
        v.DelObject = lambda h: self.deleted.append(h)
        v.DelClass = lambda name: self.deleted_classes.append(name)
        self.new_obj = None                      # override what LNewObj answers
        v.LNewObj = lambda: self.new_obj if self.new_obj is not None else 900 + len(self.dims)

    def _linear_dim(self, p1, p2, off, dt, ar, tf, to):
        if self.fail_on is not None and len(self.dims) + 1 == self.fail_on:
            raise RuntimeError("LinearDim failed")
        self.dims.append({"p1": p1, "p2": p2, "offset": off, "class": self.active_class,
                          "layer": self.active_layer})
        self.objects[900 + len(self.dims)] = {"type": 63, "pio": "", "fields": {}, "xyz": [0, 0, 0],
                                              "layer": self.active_layer, "size": [0, 0, 0]}

    def _name_class(self, name):
        if name not in self.classes:
            self.classes.append(name)
        self.active_class = name

    def add(self, type_, pio, fields, xyz, layer, size=(2.0, 0.3, 0.3)):
        h = self.next
        self.next += 1
        self.objects[h] = {"type": type_, "pio": pio, "fields": fields, "xyz": list(xyz),
                           "layer": layer, "size": list(size)}
        return h

    def _for_each(self, cb, criteria):
        for h in list(self.objects):
            o = self.objects[h]
            if "PON=" in criteria and o["pio"] != criteria.split("'")[1]:
                continue
            if "T=86" in criteria and o["type"] != 86:
                continue
            if "T=15" in criteria and o["type"] != 15:
                continue
            cb(h)


@pytest.fixture
def dimdoc(fake_vs):
    return DimDoc(fake_vs)


def load_doc(fake_vs, d, real_dim=False):
    m = load(fake_vs)
    m._extent3d = lambda h: {"center": d.objects[h]["xyz"], "size": d.objects[h]["size"]}
    m.h_uuid = lambda h: "uuid-%d" % h
    m.obj_info = lambda h: {"uuid": "uuid-%d" % h, "class": "Truss", "layer": d.objects[h]["layer"]}
    if not real_dim:
        m._dim_to_doc = lambda text: float(str(text).replace("m", "") or 0)
    m.current_document = lambda: "Plot.vwx"
    return m


def truss_plot(d):
    d.add(86, "TrussItem", {"TrussSystem": "LX 1", "PositionName": "LX 1", "Length": "4", "Symbol": "T",
                            "Type": "", "ItemType": "", "Weight": "0", "C_START_UUID": ""},
          (-2.0, 5.0, 6.0), "Truss", size=(4.0, 0.3, 0.3))
    d.add(86, "TrussItem", {"TrussSystem": "LX 1", "PositionName": "LX 1", "Length": "4", "Symbol": "T",
                            "Type": "", "ItemType": "", "Weight": "0", "C_START_UUID": "uuid-10"},
          (2.0, 5.0, 6.0), "Truss", size=(4.0, 0.3, 0.3))
    for x, unit in ((-3.0, "101"), (0.5, "102"), (3.5, "103")):
        d.add(86, "Lighting Device", {"Position": "LX 1", "Unit Number": unit, "Channel": unit},
              (x, 5.05, 5.8), "Lampen")


def test_dimension_position_from_a_truss_run(fake_vs, dimdoc):
    truss_plot(dimdoc)
    m = load_doc(fake_vs, dimdoc)
    out = m.dimension_position("LX 1", "from_start", offset=0.5, stack=0.2, class_name="Bemaßung")
    assert out["count"] == 3 and len(out["created"]) == 3 and out["created"][0] == "uuid-901"
    assert out["zero"] == [-4.0, 5.0]                      # first piece centre -2 minus half length 2
    assert out["class_created"] is True and "Bemaßung" in dimdoc.classes
    assert all(dm["class"] == "Bemaßung" and dm["layer"] == "Lampen" for dm in dimdoc.dims)
    assert [round(dm["p2"][0] - dm["p1"][0], 6) for dm in dimdoc.dims] == [1.0, 4.5, 7.5]
    assert dimdoc.active_layer == "Lampen" and dimdoc.active_class == "Keine"   # restored


def test_dimension_position_from_a_position_object(fake_vs, dimdoc):
    dimdoc.add(86, "Light Position Obj", {"Position Name": "FOH"}, (0.0, -8.0, 4.0), "Truss",
               size=(6.0, 0.2, 0.2))
    dimdoc.add(86, "Lighting Device", {"Position": "FOH", "Unit Number": "1", "Channel": "1"},
               (-1.0, -8.0, 4.0), "Lampen")
    m = load_doc(fake_vs, dimdoc)
    out = m.dimension_position("FOH", "chain")
    assert out["zero"] == [-3.0, -8.0] and out["count"] == 1


def test_dimension_position_single_truss_piece_uses_its_bbox(fake_vs, dimdoc):
    dimdoc.add(86, "TrussItem", {"TrussSystem": "LX 2", "PositionName": "LX 2", "Length": "4", "Symbol": "T",
                                 "Type": "", "ItemType": "", "Weight": "0", "C_START_UUID": ""},
               (0.0, 5.0, 6.0), "Truss", size=(4.0, 0.3, 0.3))
    dimdoc.add(86, "Lighting Device", {"Position": "LX 2", "Unit Number": "1", "Channel": "1"},
               (1.0, 5.0, 5.8), "Lampen")
    m = load_doc(fake_vs, dimdoc)
    assert m.dimension_position("LX 2", "chain")["zero"] == [-2.0, 5.0]


def test_dimension_position_errors(fake_vs, dimdoc):
    m = load_doc(fake_vs, dimdoc)
    with pytest.raises(LookupError, match="LX 9"):
        m.dimension_position("LX 9", "chain")
    truss_plot(dimdoc)
    for h in [h for h, o in dimdoc.objects.items() if o["pio"] == "Lighting Device"]:
        del dimdoc.objects[h]
    with pytest.raises(LookupError, match="no lighting devices"):
        m.dimension_position("LX 1", "chain")
    assert dimdoc.dims == []


def test_dimension_position_rolls_back_when_a_dimension_fails(fake_vs, dimdoc):
    truss_plot(dimdoc)
    dimdoc.fail_on = 2
    m = load_doc(fake_vs, dimdoc)
    with pytest.raises(RuntimeError, match="LinearDim failed"):
        m.dimension_position("LX 1", "chain", class_name="Neu")
    assert dimdoc.deleted == [901]                      # the first dimension is gone again
    assert dimdoc.deleted_classes == ["Neu"]            # and the class this call created
    assert dimdoc.active_layer == "Lampen" and dimdoc.active_class == "Keine"


@pytest.mark.parametrize("stale", [901, 10, 0, "0"])
def test_dimension_position_rolls_back_when_linear_dim_creates_nothing(fake_vs, dimdoc, stale):
    # LinearDim fails silently: LNewObj answers the previous dimension (901, on the
    # second call), an unrelated object (10, type 86) or nil (first call).
    truss_plot(dimdoc)
    m = load_doc(fake_vs, dimdoc)
    real_dim = dimdoc._linear_dim
    on_call = 2 if stale == 901 else 1

    def dim(p1, p2, off, dt, ar, tf, to):
        real_dim(p1, p2, off, dt, ar, tf, to)
        if len(dimdoc.dims) == on_call:
            dimdoc.new_obj = stale
    fake_vs.LinearDim = dim
    with pytest.raises(RuntimeError, match="LinearDim created no dimension"):
        m.dimension_position("LX 1", "chain", class_name="Neu")
    assert dimdoc.deleted == ([901] if stale == 901 else [])   # nothing journaled, nothing stray deleted
    assert dimdoc.deleted_classes == ["Neu"]
    assert dimdoc.active_layer == "Lampen" and dimdoc.active_class == "Keine"


def test_dimension_position_rollback_keeps_an_existing_class(fake_vs, dimdoc):
    truss_plot(dimdoc)
    dimdoc.fail_on = 2
    m = load_doc(fake_vs, dimdoc)
    with pytest.raises(RuntimeError):
        m.dimension_position("LX 1", "chain", class_name="Bemaßung-alt")
    assert dimdoc.deleted == [901] and dimdoc.deleted_classes == []


def test_dimension_position_without_class_name_uses_the_active_class(fake_vs, dimdoc):
    truss_plot(dimdoc)
    dimdoc.active_class = "Bemaßung-alt"
    calls = []
    orig = dimdoc._name_class
    fake_vs.NameClass = lambda n: (calls.append(n), orig(n))[1]
    m = load_doc(fake_vs, dimdoc)
    out = m.dimension_position("LX 1", "chain")
    assert out["class_created"] is False and calls == []
    assert all(dm["class"] == "Bemaßung-alt" for dm in dimdoc.dims)
    assert dimdoc.active_class == "Bemaßung-alt"


def test_dimension_position_notes_a_position_object_without_extent(fake_vs, dimdoc):
    truss_plot(dimdoc)
    dimdoc.add(86, "Light Position Obj", {"Position Name": "LX 1"}, (0, 0, 0), "Truss")
    m = load_doc(fake_vs, dimdoc)
    real = m._extent3d
    m._extent3d = lambda h: None if dimdoc.objects[h]["pio"] == "Light Position Obj" else real(h)
    out = m.dimension_position("LX 1", "chain")
    assert out["zero"] == [-4.0, 5.0] and "without extent" in out["notes"][0]


def pipe_plot(d, loc, rot, length, name="LX 1"):
    d.add(86, "Lighting Pipe", {"Name": name, "TotalLength": length}, (loc[0], loc[1], 6.0), "Truss",
          size=(0.0, 0.0, 0.0))
    d.objects[max(d.objects)]["rot"] = rot


def test_pipe_axis_from_length_parameter_with_german_decimal_comma(fake_vs, dimdoc):
    pipe_plot(dimdoc, (-4.0, 5.0), 0.0, "8,000000000000000e00m")
    for x, unit in ((-3.0, "101"), (0.5, "102"), (3.5, "103")):
        dimdoc.add(86, "Lighting Device", {"Position": "LX 1", "Unit Number": unit, "Channel": unit},
                   (x, 5.05, 5.8), "Lampen")
    m = load_doc(fake_vs, dimdoc, real_dim=True)
    out = m.dimension_position("LX 1", "from_start")
    assert out["zero"] == [-4.0, 5.0] and out["count"] == 3
    assert "length parameter" in out["notes"][0]
    assert [round(dm["p2"][0] - dm["p1"][0], 6) for dm in dimdoc.dims] == [1.0, 4.5, 7.5]


def test_pipe_axis_follows_the_rotation(fake_vs, dimdoc):
    pipe_plot(dimdoc, (2.0, 0.0), 90.0, "6m")
    dimdoc.add(86, "Lighting Device", {"Position": "LX 1", "Unit Number": "1", "Channel": "1"},
               (2.05, 2.0, 5.8), "Lampen")
    m = load_doc(fake_vs, dimdoc, real_dim=True)
    out = m.dimension_position("LX 1", "from_start")
    assert out["zero"] == [2.0, 0.0]
    assert round(dimdoc.dims[0]["p2"][1], 6) == 2.0


def test_dim_to_doc_comma_forms(fake_vs, dimdoc):
    m = load_doc(fake_vs, dimdoc, real_dim=True)
    assert round(m._dim_to_doc("8,000000000000000e00m"), 6) == 8.0
    assert round(m._dim_to_doc("1,250mm"), 6) == 1.25


def test_position_object_with_zero_extent_and_no_length_falls_through(fake_vs, dimdoc):
    dimdoc.add(86, "Light Position Obj", {"Position Name": "FOH"}, (0.0, -8.0, 4.0), "Truss",
               size=(0.0, 0.0, 0.0))
    dimdoc.add(86, "Lighting Device", {"Position": "FOH", "Unit Number": "1", "Channel": "1"},
               (-1.0, -8.0, 4.0), "Lampen")
    m = load_doc(fake_vs, dimdoc)
    with pytest.raises(LookupError, match="FOH"):
        m.dimension_position("FOH", "chain")
    assert dimdoc.dims == []
