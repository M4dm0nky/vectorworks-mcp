"""vw_insert_data_cables: cable_plan (pure), plan/insert against a fake document, formatting, tool."""
import math

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from test_dimension import DimDoc, load, load_doc  # noqa: F401
from vwmcp import app
from vwmcp.journal import Journal
from vwmcp.tools import generic, spotlight

AXIS = ([-4.9, 6.0128], [4.2, 6.0128])
TRUSS_Z = 0.29
SPLITTER = {"uuid": "s", "x": -3.3369, "y": 6.1578, "z": 0.025, "kind": "distributor", "label": "Splitter"}
LAMP_XY = [(-4.0440, 5.8928), (-2.5474, 6.1328), (-1.2639, 5.8928),
           (0.0035, 6.1328), (1.9560, 5.8928), (3.5185, 6.1328)]
LAMPS = [{"uuid": "l%d" % (i + 1), "x": x, "y": y, "z": 0.025, "kind": "lamp", "label": str(i + 1)}
         for i, (x, y) in enumerate(LAMP_XY)]


def pairs(plan):
    return [(c["start"], c["end"]) for c in plan["cables"]]


def test_splitter_and_first_three_lamps_start_at_the_nearest_end(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan([SPLITTER] + LAMPS[:3], axis=AXIS, truss_z=TRUSS_Z)
    assert plan["order"] == ["s", "l1", "l2", "l3"]
    assert pairs(plan) == [("s", "l1"), ("l1", "l2"), ("l2", "l3")]


def test_splitter_and_last_three_lamps_start_at_lamp_four(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan([SPLITTER] + LAMPS[3:], axis=AXIS, truss_z=TRUSS_Z)
    assert plan["order"] == ["s", "l4", "l5", "l6"]


def test_splitter_near_the_right_end_runs_right_to_left(fake_vs):
    m = load(fake_vs)
    right = dict(SPLITTER, x=4.0)
    plan = m.cable_plan([right] + LAMPS, axis=AXIS, truss_z=TRUSS_Z)
    assert plan["order"] == ["s", "l6", "l5", "l4", "l3", "l2", "l1"]


def test_axis_given_backwards_gives_the_same_chain(fake_vs):
    m = load(fake_vs)
    a = m.cable_plan([SPLITTER] + LAMPS, axis=AXIS, truss_z=TRUSS_Z)
    b = m.cable_plan([SPLITTER] + LAMPS, axis=(AXIS[1], AXIS[0]), truss_z=TRUSS_Z)
    assert a["order"] == b["order"] and a["total_length"] == pytest.approx(b["total_length"])


def test_lamps_only_run_left_to_right_whatever_the_input_order(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan(list(reversed(LAMPS)), axis=AXIS, truss_z=TRUSS_Z)
    assert plan["order"] == ["l1", "l2", "l3", "l4", "l5", "l6"]
    assert len(plan["cables"]) == 5                      # lamp to lamp only


def test_no_axis_is_a_nearest_neighbour_chain_from_the_splitter(fake_vs):
    m = load(fake_vs)
    shuffled = [LAMPS[4], LAMPS[0], LAMPS[5], LAMPS[2], LAMPS[1], LAMPS[3]]
    plan = m.cable_plan([SPLITTER] + shuffled)
    assert plan["order"] == ["s", "l1", "l2", "l3", "l4", "l5", "l6"]
    assert all(len(c["points"]) == 2 for c in plan["cables"])


def test_no_axis_no_splitter_starts_at_the_smallest_x(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan([LAMPS[3], LAMPS[1], LAMPS[0]])
    assert plan["order"] == ["l1", "l2", "l4"]


def test_error_cases(fake_vs):
    m = load(fake_vs)
    with pytest.raises(ValueError, match="select exactly one splitter or none"):
        m.cable_plan([SPLITTER, dict(SPLITTER, uuid="s2"), *LAMPS])
    with pytest.raises(ValueError, match="at least two"):
        m.cable_plan([LAMPS[0]])
    with pytest.raises(ValueError, match="at least two"):
        m.cable_plan([])
    with pytest.raises(ValueError, match="at least two"):
        m.cable_plan([SPLITTER])
    with pytest.raises(ValueError, match="no length"):
        m.cable_plan(LAMPS, axis=([1, 1], [1, 1]))


def test_path_shape_and_length_with_truss_routing(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan([SPLITTER, LAMPS[0]], axis=AXIS, truss_z=TRUSS_Z)
    pts = plan["cables"][0]["points"]
    assert len(pts) == 4
    assert pts[0] == pytest.approx([-3.3369, 6.1578, 0.025])
    assert pts[1] == pytest.approx([-3.3369, 6.0128, TRUSS_Z])      # foot of the splitter
    assert pts[2] == pytest.approx([-4.0440, 6.0128, TRUSS_Z])      # foot of the lamp
    assert pts[3] == pytest.approx([-4.0440, 5.8928, 0.025])
    up = 0.1450 ** 2 + (TRUSS_Z - 0.025) ** 2
    exp = math.sqrt(up) + 0.7071 + math.sqrt(0.1200 ** 2 + (TRUSS_Z - 0.025) ** 2)
    assert plan["cables"][0]["length"] == pytest.approx(exp, abs=1e-4)
    assert plan["total_length"] == pytest.approx(plan["cables"][0]["length"])


def test_a_foot_on_its_neighbour_is_dropped(fake_vs):
    m = load(fake_vs)
    a = {"uuid": "a", "x": 0.0, "y": 6.0128, "z": TRUSS_Z, "kind": "lamp", "label": "a"}   # on the truss
    b = {"uuid": "b", "x": 1.0, "y": 6.0128, "z": 0.0, "kind": "lamp", "label": "b"}
    pts = m.cable_plan([a, b], axis=AXIS, truss_z=TRUSS_Z)["cables"][0]["points"]
    assert pts == [[0.0, 6.0128, TRUSS_Z], [1.0, 6.0128, TRUSS_Z], [1.0, 6.0128, 0.0]]
    c = {"uuid": "c", "x": 0.0, "y": 7.0, "z": 0.0, "kind": "lamp", "label": "c"}          # same foot as a
    pts = m.cable_plan([a, c], axis=AXIS, truss_z=TRUSS_Z)["cables"][0]["points"]
    assert pts == [[0.0, 6.0128, TRUSS_Z], [0.0, 7.0, 0.0]]
    for i, p in enumerate(pts[1:], 1):
        assert math.dist(p, pts[i - 1]) > 1e-6


def test_axis_without_truss_z_runs_straight(fake_vs):
    m = load(fake_vs)
    plan = m.cable_plan(LAMPS[:2], axis=AXIS)
    assert len(plan["cables"][0]["points"]) == 2


# ---- the Length string ---------------------------------------------------------------

@pytest.mark.parametrize("length,comma,expected", [
    (2.66606, True, "2,6661m"), (2.66606, False, "2.6661m"), (0.0, True, "0,0000m"),
    (12.5, False, "12.5000m"),
])
def test_length_text(fake_vs, length, comma, expected):
    m = load(fake_vs)
    fake_vs.GetUnits = lambda: (0, 0, 0, 0.0254, "m", "m2")
    assert m._cable_length_text(length, comma) == expected


def test_length_text_converts_document_units_to_metres(fake_vs):
    m = load(fake_vs)
    fake_vs.GetUnits = lambda: (0, 0, 0, 25.4, "mm", "mm2")       # millimetres
    assert m._cable_length_text(2666.06, True) == "2,6661m"


# ---- plan and insert against a fake document ----------------------------------------

class CableDoc(DimDoc):
    """DimDoc plus selection, uuids, 3D polylines and CableObject creation."""

    def __init__(self, vs):
        super().__init__(vs)
        self.selected, self.poly, self.last_new = [], [], 0
        self.fail_on_cable = None
        self.resets, self.layer_calls = [], []
        v = vs
        v.GetObjectUuid = lambda h: "uuid-%d" % h
        v.GetObjectByUuid = lambda u: int(u[5:]) if u.startswith("uuid-") and int(u[5:]) in self.objects else 0
        v.FSActLayer = lambda: self.selected[0] if self.selected else 0
        v.NextSObj = self._next_sel
        v.DSelectAll = lambda: self.selected.clear()
        v.SetSelect = lambda h: self.selected.append(h)
        v.Num2Str = lambda places, val: ("%.*f" % (places, val)).replace(".", ",")
        v.BeginPoly3D = lambda: self.poly.clear()
        v.Add3DPt = lambda p: self.poly.append(tuple(p))
        v.EndPoly3D = self._end_poly
        v.LNewObj = lambda: self.last_new
        v.ConvertToNURBS = lambda h, keep: h
        v.CreateCustomObjectPath = self._create_cable
        v.SetRField = self._set_field
        v.ResetObject = lambda h: self.resets.append(h)
        v.DelObject = self._del
        v.Layer = self._layer
        v.GetTypeN = lambda h: self.objects[h]["type"]
        v.FSymDef = lambda: 0           # no symbol definitions, so no cable styles (test_cable_styles adds them)

    def _layer(self, name):
        self.layer_calls.append(name)
        self.active_layer = name

    def _next_sel(self, h):
        i = self.selected.index(h)
        return self.selected[i + 1] if i + 1 < len(self.selected) else 0

    def _end_poly(self):
        self.last_new = self.add(21, "", {}, (0, 0, 0), self.active_layer)

    def _create_cable(self, name, path, profile):
        if self.fail_on_cable is not None and len(self.cables()) + 1 == self.fail_on_cable:
            raise RuntimeError("no cable")
        return self.add(86, name, {}, self.poly[0], self.active_layer)

    def _set_field(self, h, rec, field, value):
        self.objects[h]["fields"][field] = value

    def _del(self, h):
        self.deleted.append(h)
        self.objects.pop(h, None)

    def cables(self):
        return [h for h, o in self.objects.items() if o["pio"] == "CableObject"]


def plot(d, position="LX 1", zero_marker=True, with_splitter=True):
    d.add(86, "TrussItem", {"TrussSystem": position, "PositionName": position, "Length": "10",
                            "Symbol": "T", "Type": "", "ItemType": "", "Weight": "0",
                            "C_START_UUID": ""}, (0.0, 6.0128, 0.29), "Truss", size=(9.1, 0.3, 0.3))
    h = {}
    if with_splitter:
        h["s"] = d.add(86, "DistributorObject", {"Name": "Splitter A", **{"OutputUUID%d" % n: ""
                                                                           for n in range(1, 17)}},
                       (-3.3369, 6.1578, 0.025), "Lampen")
    for i, (x, y) in enumerate(LAMP_XY):
        h["l%d" % (i + 1)] = d.add(86, "Lighting Device", {
            "Position": position, "Symbol Name": "Fresnel", "Unit Number": str(i + 1),
            "Channel": str(i + 1)}, (x, y, 0.025), "Lampen")
    if zero_marker:
        h["z"] = d.add(86, "Lighting Device", {"Position": position, "Symbol Name": "Nullpunkt"},
                       (-4.6, 6.0128, 0.025), "Lampen")
    h["wall"] = d.add(5, "", {}, (0, 0, 0), "Lampen")
    return h


def doc(fake_vs):
    d = CableDoc(fake_vs)
    h = plot(d)
    m = load_doc(fake_vs, d)
    return d, h, m


def uu(h, *keys):
    return ["uuid-%d" % h[k] for k in keys]


def test_plan_reads_the_selection_and_classifies(fake_vs):
    d, h, m = doc(fake_vs)
    d.selected = [h[k] for k in ("s", "l2", "l1", "l3", "z", "wall")]
    out = m.plan_data_cables()
    assert out["document"] == "Plot.vwx" and out["position"] == "LX 1"
    assert "truss run" in out["axis_source"]
    assert out["selection"]["distributors"] == 1 and out["selection"]["lamps"] == 3
    assert {i["type"] for i in out["selection"]["ignored"]} == {"Nullpunkt", "Polygon"}
    assert [o["label"] for o in out["order"]] == ["Splitter A", "1", "2", "3"]
    assert [o["kind"] for o in out["order"]] == ["distributor", "lamp", "lamp", "lamp"]
    c = out["cables"][0]
    assert set(c) == {"start", "end", "start_label", "end_label", "length_m", "exists"}
    assert c["start_label"] == "Splitter A" and c["end_label"] == "1" and c["exists"] is False
    assert out["total_length_m"] == pytest.approx(sum(x["length_m"] for x in out["cables"]))
    assert out["notes"] == []
    assert not d.cables() and d.poly == []                 # read-only


def test_plan_uses_the_given_uuids_and_needs_a_selection(fake_vs):
    d, h, m = doc(fake_vs)
    with pytest.raises(LookupError, match="nothing is selected"):
        m.plan_data_cables()
    out = m.plan_data_cables(uu(h, "l1", "l2"))
    assert [o["label"] for o in out["order"]] == ["1", "2"] and out["selection"]["distributors"] == 0


def test_plan_without_a_position_runs_straight_and_says_so(fake_vs):
    d, h, m = doc(fake_vs)
    d.objects[h["l1"]]["fields"]["Position"] = ""
    out = m.plan_data_cables(uu(h, "l1", "l2"))
    assert out["position"] is None and out["axis_source"] is None
    assert any("straight" in n for n in out["notes"])


def test_plan_falls_back_to_the_highest_object_when_the_truss_height_is_unknown(fake_vs):
    d, h, m = doc(fake_vs)
    m._cable_position_z = lambda position: None
    d.objects[h["l2"]]["xyz"][2] = 0.5
    out = m.plan_data_cables(uu(h, "l1", "l2"))
    assert any("truss height unknown" in n for n in out["notes"])
    # up 0.75 + along + down 0.25 is longer than the straight line
    assert out["cables"][0]["length_m"] > 1.0


def test_plan_marks_pairs_that_already_have_a_data_cable(fake_vs):
    d, h, m = doc(fake_vs)
    d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": "uuid-%d" % h["l2"],
                              "EndObjectUUID": "uuid-%d" % h["l1"]}, (0, 0, 0), "Lampen")
    d.add(86, "CableObject", {"CableType": "PowerCable", "StartObjectUUID": "uuid-%d" % h["l2"],
                              "EndObjectUUID": "uuid-%d" % h["l3"]}, (0, 0, 0), "Lampen")
    out = m.plan_data_cables(uu(h, "l1", "l2", "l3"))
    assert [c["exists"] for c in out["cables"]] == [True, False]       # power cable does not count
    assert any("already" in n for n in out["notes"])


def test_insert_draws_the_cables_as_in_the_live_recipe(fake_vs):
    d, h, m = doc(fake_vs)
    d.selected = [h["l1"], h["wall"]]
    out = m.insert_data_cables(uu(h, "s", "l1", "l2"))
    cables = d.cables()
    assert len(cables) == 2 and out["created"] == ["uuid-%d" % c for c in cables]
    f = d.objects[cables[0]]["fields"]
    assert f["CableType"] == "DataCable" and f["StartConector"] == "XLR5M" and f["EndConnector"] == "XLR5M"
    assert f["StartObjectUUID"] == "uuid-%d" % h["s"] and f["EndObjectUUID"] == "uuid-%d" % h["l1"]
    assert f["Length"].endswith("m") and "," in f["Length"] and len(f["Length"].split(",")[1]) == 5
    assert float(f["Length"][:-1].replace(",", ".")) == pytest.approx(out["cables"][0]["length_m"], abs=1e-4)
    assert list(d.objects[cables[0]]["xyz"]) == [-3.3369, 6.1578, 0.025]       # first vertex
    assert out["cables"][0]["cable_uuid"] == out["created"][0]
    assert cables[0] in d.resets
    # splitter: cable uuid in the first empty output, then reset
    assert out["distributor"] == {"uuid": "uuid-%d" % h["s"], "field": "OutputUUID1", "before": ""}
    assert d.objects[h["s"]]["fields"]["OutputUUID1"] == out["created"][0]
    assert h["s"] in d.resets
    assert d.selected == [h["l1"], h["wall"]]                   # selection kept
    assert d.active_layer == "Lampen"


def test_insert_uses_the_first_empty_output_and_the_chosen_connector(fake_vs):
    d, h, m = doc(fake_vs)
    d.objects[h["s"]]["fields"]["OutputUUID1"] = "uuid-%d" % h["l2"]   # an object that exists
    d.objects[h["s"]]["fields"]["OutputUUID2"] = "uuid-%d" % h["l3"]
    out = m.insert_data_cables(uu(h, "s", "l1"), connector="XLR3M")
    assert out["distributor"]["field"] == "OutputUUID3"
    assert d.objects[d.cables()[0]]["fields"]["StartConector"] == "XLR3M"


def test_insert_reuses_an_output_whose_cable_was_deleted(fake_vs):
    # Live 2026-11-28: deleting a cable by hand leaves its UUID in the splitter's output.
    d, h, m = doc(fake_vs)
    d.objects[h["s"]]["fields"]["OutputUUID1"] = "uuid-%d" % h["l2"]
    d.objects[h["s"]]["fields"]["OutputUUID2"] = "uuid-999999"
    out = m.insert_data_cables(uu(h, "s", "l1"))
    assert out["distributor"] == {"uuid": "uuid-%d" % h["s"], "field": "OutputUUID2",
                                  "before": "uuid-999999"}


def test_insert_without_splitter_touches_no_splitter(fake_vs):
    d, h, m = doc(fake_vs)
    out = m.insert_data_cables(uu(h, "l1", "l2", "l3"))
    assert len(out["created"]) == 2 and out["distributor"] is None
    assert h["s"] not in d.resets


def test_insert_skips_existing_pairs(fake_vs):
    d, h, m = doc(fake_vs)
    d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": "uuid-%d" % h["l1"],
                              "EndObjectUUID": "uuid-%d" % h["l2"]}, (0, 0, 0), "Lampen")
    out = m.insert_data_cables(uu(h, "l1", "l2", "l3"))
    assert len(out["created"]) == 1 and len(d.cables()) == 2
    assert [c["exists"] for c in out["cables"]] == [True, False]


def test_insert_with_everything_connected_creates_nothing(fake_vs):
    d, h, m = doc(fake_vs)
    d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": "uuid-%d" % h["l1"],
                              "EndObjectUUID": "uuid-%d" % h["l2"]}, (0, 0, 0), "Lampen")
    out = m.insert_data_cables(uu(h, "l1", "l2"))
    assert out["created"] == [] and out["distributor"] is None and d.poly == []


def test_insert_puts_each_cable_on_the_layer_of_its_start_object(fake_vs):
    d, h, m = doc(fake_vs)
    d.objects[h["l1"]]["layer"] = "Truss"
    m.insert_data_cables(uu(h, "l1", "l2", "l3"))
    assert [d.objects[c]["layer"] for c in d.cables()] == ["Truss", "Lampen"]
    assert d.active_layer == "Lampen"                                    # restored


def test_insert_rolls_back_when_a_cable_fails(fake_vs):
    d, h, m = doc(fake_vs)
    d.fail_on_cable = 2
    with pytest.raises(RuntimeError, match="no cable"):
        m.insert_data_cables(uu(h, "s", "l1", "l2"))
    assert d.cables() == []                                        # the first one is gone again
    assert d.objects[h["s"]]["fields"]["OutputUUID1"] == ""         # splitter restored
    assert d.active_layer == "Lampen"


def test_insert_refuses_a_full_splitter_before_drawing(fake_vs):
    d, h, m = doc(fake_vs)
    for n in range(1, 17):
        d.objects[h["s"]]["fields"]["OutputUUID%d" % n] = "uuid-%d" % h["l2"]
    with pytest.raises(RuntimeError, match="all 16 outputs"):
        m.insert_data_cables(uu(h, "s", "l1"))
    assert d.poly == [] and d.cables() == []


def test_insert_errors_come_from_the_plan(fake_vs):
    d, h, m = doc(fake_vs)
    with pytest.raises(ValueError, match="at least two"):
        m.insert_data_cables(uu(h, "l1"))
    with pytest.raises(ValueError, match="connector"):
        m.insert_data_cables(uu(h, "l1", "l2"), connector=" ")


def test_revert_clears_the_splitter_output_and_deletes_cables(fake_vs):
    d, h, m = doc(fake_vs)
    out = m.insert_data_cables(uu(h, "s", "l1"))
    ops = [{"op": "created", "uuid": u} for u in out["created"]]
    dd = out["distributor"]
    ops.append({"op": "fields", "uuid": dd["uuid"], "record": "DistributorObject",
                "before": {dd["field"]: dd["before"]}})
    res = m.revert(ops)
    assert res["deleted"] == 1 and res["restored"] == 1 and res["missing"] == []
    assert d.cables() == [] and d.objects[h["s"]]["fields"]["OutputUUID1"] == ""
    assert h["s"] in d.resets


# ---- the tool -------------------------------------------------------------------------

PLAN = {"document": "Plot.vwx", "position": "LX 1", "axis_source": "truss run LX 1",
        "selection": {"distributors": 1, "lamps": 2, "ignored": []},
        "order": [{"uuid": "s", "kind": "distributor", "label": "Splitter A"},
                  {"uuid": "l1", "kind": "lamp", "label": "1"}, {"uuid": "l2", "kind": "lamp", "label": "2"}],
        "cables": [{"start": "s", "end": "l1", "start_label": "Splitter A", "end_label": "1",
                    "length_m": 1.2, "exists": False},
                   {"start": "l1", "end": "l2", "start_label": "1", "end_label": "2",
                    "length_m": 2.0, "exists": False}],
        "total_length_m": 3.2, "notes": []}


class FakeVW:
    def __init__(self, created=("c1", "c2")):
        self.calls, self.created = [], list(created)

    def __call__(self, fn, **kw):
        self.calls.append((fn, kw))
        if fn == "plan_data_cables":
            return dict(PLAN)
        if fn == "insert_data_cables":
            dist = {"uuid": "s", "field": "OutputUUID2", "before": ""} if self.created else None
            return {**PLAN, "created": self.created, "distributor": dist}
        if fn == "refresh_objects":
            return {"reset": len(kw["uuids"])}
        if fn == "current_document":
            return "Plot.vwx"
        if fn == "revert":
            return {"document": "Plot.vwx", "reverted": len(kw["ops"])}
        if fn == "reapply_fields":
            return {"reapplied": len(kw["items"])}
        raise AssertionError(fn)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    f = FakeVW()
    for mod in (app, generic, spotlight):
        monkeypatch.setattr(mod, "vw", f)
    journal = Journal(tmp_path / "j.jsonl")
    monkeypatch.setattr(app, "get_journal", lambda: journal)
    required = []
    monkeypatch.setattr(spotlight.app, "require_document", lambda d: required.append(d))
    monkeypatch.setattr(spotlight, "cable_style_library", lambda: ["LIB/NYX.vwx", "LIB/Cable.vwx"])
    f.required, f.journal = required, journal
    return f


def test_dry_run_only_plans(fake):
    out = spotlight.vw_insert_data_cables(dry_run=True)
    assert [c[0] for c in fake.calls] == ["plan_data_cables"]
    assert fake.required == [] and fake.journal._load() == []
    assert out["written"] is False and out["total_length_m"] == 3.2 and "created" not in out


def test_write_journals_created_and_the_splitter_field_and_refreshes(fake):
    out = spotlight.vw_insert_data_cables(uuids=["s", "l1", "l2"], connector="XLR3M", document="Plot.vwx")
    assert fake.required == ["Plot.vwx"]
    assert fake.calls[0] == ("insert_data_cables", {"uuids": ["s", "l1", "l2"], "connector": "XLR3M",
                                                    "style": None, "style_library": ["LIB/NYX.vwx", "LIB/Cable.vwx"]})
    assert out["written"] is True and out["created"] == ["c1", "c2"] and out["document"] == "Plot.vwx"
    assert fake.calls[-1] == ("refresh_objects", {"uuids": ["c1", "c2"]})
    r = generic.vw_revert_last()
    assert r["reverted_tool"] == "vw_insert_data_cables"
    assert next(c for c in fake.calls if c[0] == "revert")[1]["ops"] == [
        {"op": "created", "uuid": "c1"}, {"op": "created", "uuid": "c2"},
        {"op": "fields", "uuid": "s", "record": "DistributorObject", "before": {"OutputUUID2": ""}}]
    assert fake.calls[-1] == ("reapply_fields", {"items": [
        {"uuid": "s", "record": "DistributorObject", "values": {"OutputUUID2": ""}}]})
    assert r["distributor_reapplied"] == 1


def test_nothing_to_draw_is_not_journaled(fake):
    fake.created = []
    out = spotlight.vw_insert_data_cables(document="Plot.vwx")
    assert out["written"] is False and out["created"] == []
    assert fake.journal._load() == []
    assert [c[0] for c in fake.calls] == ["insert_data_cables"]


def test_an_imported_cable_style_is_journaled_after_the_cables(fake, monkeypatch):
    real = fake.__call__

    def with_style(fn, **kw):
        out = real(fn, **kw)
        if fn == "insert_data_cables":
            out = {**out, "cable_style": "Data XLR5-XLR5", "style_imported": "Data XLR5-XLR5"}
        return out
    monkeypatch.setattr(spotlight, "vw", with_style)
    spotlight.vw_insert_data_cables(uuids=["s", "l1", "l2"], document="Plot.vwx")
    ops = fake.journal._load()[-1]["ops"]
    assert ops[0] == {"op": "created", "uuid": "c1"}
    assert ops[-1] == {"op": "resource", "name": "Data XLR5-XLR5"}
