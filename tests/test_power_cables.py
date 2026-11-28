"""vw_insert_power_cables: power_plan (pure), plan/insert against a fake document, tool."""
import math

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from test_cables import AXIS, LAMP_XY, TRUSS_Z, CableDoc, plot, uu
from test_dimension import load, load_doc
from vwmcp import app
from vwmcp.journal import Journal
from vwmcp.tools import generic, spotlight

BOX = {"uuid": "box", "x": -3.27, "y": 5.73, "z": 0.025, "label": "HAN-16 6-way Plugbox"}
L = [{"uuid": "l%d" % (i + 1), "x": x, "y": y, "z": 0.025, "label": str(i + 1)}
     for i, (x, y) in enumerate(LAMP_XY)]


def plan(m, mode="left", **kw):
    kw.setdefault("axis", AXIS)
    kw.setdefault("truss_z", TRUSS_Z)
    kw.setdefault("sockets", 6)
    return m.power_plan(BOX, kw.pop("lamps", L), mode, **kw)


def socket_of(p):
    return dict((a["lamps"][0], a["socket"]) for a in p["assignment"])


# ---- power_plan (pure) ----------------------------------------------------------------

def test_left_gives_the_lamps_left_to_right_the_sockets_in_order(fake_vs):
    m = load(fake_vs)
    p = plan(m, "left", lamps=list(reversed(L)))
    assert [(a["socket"], a["lamps"]) for a in p["assignment"]] == [(i, ["l%d" % i]) for i in range(1, 7)]
    assert p["lamps_left_to_right"] == ["l1", "l2", "l3", "l4", "l5", "l6"] and p["unassigned"] == []
    assert p["sockets"] == 6 and p["used"] == []
    assert [(c["socket"], c["start"], c["end"]) for c in p["cables"]] == [(i, "box", "l%d" % i) for i in range(1, 7)]


def test_right_runs_from_the_right(fake_vs):
    m = load(fake_vs)
    p = plan(m, "right")
    assert [(a["socket"], a["lamps"][0]) for a in p["assignment"]] == [(i, "l%d" % (7 - i)) for i in range(1, 7)]


def test_center_takes_the_lamps_left_of_the_box_nearest_first_then_the_right_ones(fake_vs):
    m = load(fake_vs)
    p = plan(m, "center")
    assert socket_of(p) == {"l1": 1, "l2": 2, "l3": 3, "l4": 4, "l5": 5, "l6": 6}
    # two lamps left of the box: the nearer one gets the first socket
    box = dict(BOX, x=-1.0)
    p = m.power_plan(box, [L[0], L[1], L[2], L[3]], "center", sockets=6, axis=AXIS, truss_z=TRUSS_Z)
    assert socket_of(p) == {"l3": 1, "l2": 2, "l1": 3, "l4": 4}


def test_a_lamp_exactly_at_the_box_counts_as_right(fake_vs):
    m = load(fake_vs)
    at = {"uuid": "at", "x": BOX["x"], "y": 6.0, "z": 0.025, "label": "at"}
    p = m.power_plan(BOX, [L[0], at, L[1]], "center", sockets=6, axis=AXIS)
    assert socket_of(p) == {"l1": 1, "at": 2, "l2": 3}


def test_occupied_sockets_are_skipped_and_too_many_lamps_fail(fake_vs):
    m = load(fake_vs)
    p = plan(m, "left", lamps=L[:5], used={1: "c"})
    assert [a["socket"] for a in p["assignment"]] == [2, 3, 4, 5, 6] and p["used"] == [1]
    with pytest.raises(ValueError, match=r"6 lamps but only 5 free sockets on HAN-16 6-way Plugbox"):
        plan(m, "left", used={1: "c"})
    for mode in ("right", "center"):
        with pytest.raises(ValueError, match="6 lamps but only 5 free"):
            plan(m, mode, used={3: "c"})


def test_manual_chains_nearest_first_and_reports_unassigned(fake_vs):
    m = load(fake_vs)
    p = plan(m, "manual", assignments=[{"socket": 5, "lamps": ["l6"]}, {"socket": 2, "lamps": ["l3", "l2"]}])
    assert p["assignment"] == [{"socket": 2, "lamps": ["l2", "l3"]}, {"socket": 5, "lamps": ["l6"]}]
    assert [(c["socket"], c["start"], c["end"]) for c in p["cables"]] == [
        (2, "box", "l2"), (2, "l2", "l3"), (5, "box", "l6")]
    assert p["unassigned"] == ["l1", "l4", "l5"]


def test_manual_chain_with_lamps_on_both_sides_is_still_nearest_first(fake_vs):
    m = load(fake_vs)
    box = dict(BOX, x=-2.0)
    p = m.power_plan(box, L[:3], "manual", sockets=6, axis=AXIS,
                     assignments=[{"socket": 1, "lamps": ["l1", "l3", "l2"]}])
    assert p["assignment"][0]["lamps"] == ["l2", "l3", "l1"]       # 0.55, 0.74, 1.96 m away


@pytest.mark.parametrize("assignments,message", [
    ([{"socket": 7, "lamps": ["l1"]}], "outside 1..6"),
    ([{"socket": 0, "lamps": ["l1"]}], "outside 1..6"),
    ([{"socket": 1, "lamps": ["l1"]}, {"socket": 1, "lamps": ["l2"]}], "listed twice"),
    ([{"socket": 1, "lamps": ["l1"]}, {"socket": 2, "lamps": ["l1"]}], "on two sockets"),
    ([{"socket": 1, "lamps": ["l1", "l1"]}], "on two sockets"),
    ([{"socket": 1, "lamps": ["nope"]}], "unknown lamp nope"),
    ([{"socket": 1, "lamps": []}], "no lamps"),
    ([{"socket": 3, "lamps": ["l1"]}], "already occupied"),
    (None, "needs assignments"),
])
def test_manual_validation(fake_vs, assignments, message):
    m = load(fake_vs)
    with pytest.raises(ValueError, match=message):
        plan(m, "manual", assignments=assignments, used={3: "c"})


def test_mode_and_lamp_errors(fake_vs):
    m = load(fake_vs)
    with pytest.raises(ValueError, match="mode must be"):
        plan(m, "up")
    with pytest.raises(ValueError, match="no lamps"):
        plan(m, "left", lamps=[])


def test_path_and_length_run_over_the_truss_feet(fake_vs):
    m = load(fake_vs)
    c = plan(m, "left", lamps=[L[0]])["cables"][0]
    assert len(c["points"]) == 4
    assert c["points"][0] == pytest.approx([-3.27, 5.73, 0.025])
    assert c["points"][1] == pytest.approx([-3.27, 6.0128, TRUSS_Z])
    assert c["points"][2] == pytest.approx([-4.0440, 6.0128, TRUSS_Z])
    assert c["points"][3] == pytest.approx([-4.0440, 5.8928, 0.025])
    exp = (math.sqrt(0.2828 ** 2 + (TRUSS_Z - 0.025) ** 2) + 0.774
           + math.sqrt(0.12 ** 2 + (TRUSS_Z - 0.025) ** 2))
    assert c["length"] == pytest.approx(exp, abs=1e-3)


def test_daisy_chain_second_cable_starts_at_the_first_lamp_and_no_axis_goes_straight(fake_vs):
    m = load(fake_vs)
    p = m.power_plan(BOX, L[:2], "manual", sockets=6, assignments=[{"socket": 1, "lamps": ["l1", "l2"]}])
    assert [len(c["points"]) for c in p["cables"]] == [2, 2]
    assert p["cables"][1]["start"] == "l2" and p["cables"][1]["end"] == "l1" or \
        p["cables"][1]["start"] == "l1"        # chain by distance along x: l2 (0.72 m) is nearer than l1 (0.77 m)
    assert p["assignment"][0]["lamps"] == ["l2", "l1"]


@pytest.mark.parametrize("name,symbol,expected", [
    ("HAN-16 6-way Plugbox", "", 6), ("5-Pin DMX Splitter 4 Way", "", 4), ("Box 8way", "", 8),
    ("Plugbox", "Distro 12 WAY", 12), ("HAN-16", "", 16), ("", "", 16), ("0-way", "", 16),
])
def test_socket_count(fake_vs, name, symbol, expected):
    assert load(fake_vs)._socket_count(name, symbol) == expected


# ---- against a fake document -----------------------------------------------------------

def pdoc(fake_vs, name="HAN-16 6-way Plugbox"):
    d = CableDoc(fake_vs)
    h = plot(d, with_splitter=False)
    h["box"] = d.add(86, "DistributorObject", {"Name": name, **{"OutputUUID%d" % n: "" for n in range(1, 17)}},
                     (-3.27, 5.73, 0.025), "Lampen")
    for i in range(1, 7):
        f = d.objects[h["l%d" % i]]["fields"]
        f.update({"UniverseAddress": "0/0", "Circuit Number": "", "Dimmer": "", "Inst Type": "Fresnel"})
    m = load_doc(fake_vs, d)
    return d, h, m


def sel(h, *keys):
    return uu(h, *keys)


ALL = ("box", "l1", "l2", "l3", "l4", "l5", "l6")


def test_plan_shape(fake_vs):
    d, h, m = pdoc(fake_vs)
    d.selected = [h[k] for k in ALL + ("z", "wall")]
    out = m.plan_power_cables(mode="center")
    assert out["document"] == "Plot.vwx" and out["position"] == "LX 1" and out["mode"] == "center"
    assert out["distributor"] == {"uuid": "uuid-%d" % h["box"], "label": "HAN-16 6-way Plugbox",
                                  "sockets": 6, "used": [], "kind": "plugin"}
    assert [l["label"] for l in out["lamps"]] == ["1", "2", "3", "4", "5", "6"]
    assert set(out["lamps"][0]) == {"uuid", "label", "unit_number", "inst_type", "x_m", "circuit"}
    assert out["lamps"][0]["x_m"] == pytest.approx(-0.774, abs=1e-3) and out["lamps"][1]["x_m"] > 0
    assert out["assignment"][0] == {"socket": 1, "lamps": ["uuid-%d" % h["l1"]]}
    c = out["cables"][0]
    assert set(c) == {"socket", "start", "end", "start_label", "end_label", "length_m", "exists"}
    assert c["start_label"] == "HAN-16 6-way Plugbox" and c["exists"] is False
    assert out["total_length_m"] == pytest.approx(sum(x["length_m"] for x in out["cables"]))
    assert out["unassigned"] == [] and out["selection"]["distributors"] == 1
    assert {i["type"] for i in out["selection"]["ignored"]} == {"Nullpunkt", "Polygon"}
    assert not d.cables()                                                  # read-only


def test_plan_needs_exactly_one_plug_box(fake_vs):
    d, h, m = pdoc(fake_vs)
    with pytest.raises(ValueError, match="exactly one plug box"):
        m.plan_power_cables(sel(h, "l1", "l2"))
    h["box2"] = d.add(86, "DistributorObject", {"Name": "x"}, (0, 0, 0), "Lampen")
    with pytest.raises(ValueError, match="exactly one plug box"):
        m.plan_power_cables(sel(h, "box", "box2", "l1"))


def test_plan_sockets_override_and_fallback(fake_vs):
    d, h, m = pdoc(fake_vs, name="Distro")
    assert m.plan_power_cables(sel(h, "box", "l1"))["distributor"]["sockets"] == 16
    assert m.plan_power_cables(sel(h, "box", "l1"), sockets=4)["distributor"]["sockets"] == 4
    with pytest.raises(ValueError, match="between 1 and 16"):
        m.plan_power_cables(sel(h, "box", "l1"), sockets=17)


def test_plan_lists_occupied_sockets_with_the_lamps_of_the_strand_and_ignores_stale_ones(fake_vs):
    d, h, m = pdoc(fake_vs)
    box, l5, l6 = "uuid-%d" % h["box"], "uuid-%d" % h["l5"], "uuid-%d" % h["l6"]
    c1 = d.add(86, "CableObject", {"CableType": "JumperCable", "StartObjectUUID": box, "EndObjectUUID": l5},
               (0, 0, 0), "Lampen")
    d.add(86, "CableObject", {"CableType": "JumperCable", "StartObjectUUID": l5, "EndObjectUUID": l6},
          (0, 0, 0), "Lampen")
    d.objects[h["box"]]["fields"]["OutputUUID1"] = "uuid-%d" % c1
    d.objects[h["box"]]["fields"]["OutputUUID2"] = "uuid-999999"          # stale: counts as free
    out = m.plan_power_cables(sel(h, "box", "l1", "l2"), mode="left")
    assert out["distributor"]["used"] == [{"socket": 1, "cable_uuid": "uuid-%d" % c1, "lamps": ["5", "6"]}]
    assert [a["socket"] for a in out["assignment"]] == [2, 3]


def test_plan_marks_existing_jumper_pairs_in_either_direction_and_ignores_data_cables(fake_vs):
    d, h, m = pdoc(fake_vs)
    box, l1, l2 = "uuid-%d" % h["box"], "uuid-%d" % h["l1"], "uuid-%d" % h["l2"]
    d.add(86, "CableObject", {"CableType": "JumperCable", "StartObjectUUID": l1, "EndObjectUUID": box},
          (0, 0, 0), "Lampen")
    d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": box, "EndObjectUUID": l2},
          (0, 0, 0), "Lampen")
    out = m.plan_power_cables(sel(h, "box", "l1", "l2"))
    assert [c["exists"] for c in out["cables"]] == [True, False]
    assert any("already" in n for n in out["notes"])
    assert out["total_length_m"] == pytest.approx(out["cables"][1]["length_m"])


def test_insert_draws_jumper_cables_with_constant_style_and_writes_socket_and_lamp_fields(fake_vs):
    d, h, m = pdoc(fake_vs)
    d.objects[h["l1"]]["fields"].update({"Unit Number": "11", "Dimmer": "D7", "UniverseAddress": "1/5"})
    d.selected = [h["l1"], h["wall"]]
    out = m.insert_power_cables(sel(h, "box", "l1", "l2", "l3"), mode="center")
    cables = d.cables()
    assert len(cables) == 3 and out["created"] == ["uuid-%d" % c for c in cables]
    f = d.objects[cables[0]]["fields"]
    assert f["CableType"] == "JumperCable" and f["StartConector"] == "CEE 7/7" and f["EndConnector"] == "CEE 7/7"
    assert f["StartObjectUUID"] == "uuid-%d" % h["box"] and f["EndObjectUUID"] == "uuid-%d" % h["l1"]
    assert f["RebuildCableParts"] == "True" and "," in f["Length"] and f["Length"].endswith("m")
    assert (f["StartLabelsClass"], f["MiddleLabelsClass"], f["EndLabelsClass"], f["TerminatorClass"]) == (
        "Cable-Jumper-Start Label", "Cable-Jumper-Middle Label", "Cable-Jumper-End Label",
        "Cable-Jumper-Terminator")
    assert (f["LineStyle"], f["MarkerStart"], f["MarkerStart_Angle"], f["MarkerEnd"]) == ("2", "2", "0", "0")
    assert cables[0] in d.resets
    bf = d.objects[h["box"]]["fields"]
    assert [bf["OutputUUID%d" % n] for n in (1, 2, 3)] == out["created"]
    assert bf["FixtureAt_1_Position"] == "LX 1" and bf["FixtureAt_1_UniverseAddress"] == "1/5"
    assert bf["FixtureAt_1_UnitNumber"] == "11" and bf["FixtureAt_1_Dimmer"] == "D7"
    assert bf["FixtureAt_2_UnitNumber"] == "2" and bf["FixtureAt_2_UniverseAddress"] == "0/0"
    assert [d.objects[h["l%d" % i]]["fields"]["Circuit Number"] for i in (1, 2, 3)] == [
        "Output 1", "Output 2", "Output 3"]
    assert h["l1"] in d.resets and h["box"] in d.resets
    assert out["distributor"]["uuid"] == "uuid-%d" % h["box"]
    assert out["distributor"]["before"]["OutputUUID1"] == "" and out["distributor"]["before"][
        "FixtureAt_1_Position"] == ""
    assert out["lamps_written"] == [{"uuid": "uuid-%d" % h["l%d" % i], "before": {"Circuit Number": ""}}
                                    for i in (1, 2, 3)]
    assert d.selected == [h["l1"], h["wall"]]                              # selection kept
    assert d.active_layer == "Lampen"


def test_insert_copies_the_style_of_an_existing_jumper_cable(fake_vs):
    d, h, m = pdoc(fake_vs)
    d.add(86, "CableObject", {"CableType": "JumperCable", "StartLabelsClass": "My-Start", "MiddleLabelsClass": "",
                              "EndLabelsClass": "My-End", "TerminatorClass": "My-Term", "LineStyle": "5",
                              "MarkerStart": "3", "MarkerStart_Angle": "90", "MarkerEnd": "1",
                              "StartObjectUUID": "x", "EndObjectUUID": "y"}, (0, 0, 0), "Lampen")
    d.add(86, "CableObject", {"CableType": "DataCable", "StartLabelsClass": "Data-Start"}, (0, 0, 0), "Lampen")
    m.insert_power_cables(sel(h, "box", "l1"))
    f = d.objects[d.cables()[-1]]["fields"]
    assert (f["StartLabelsClass"], f["EndLabelsClass"], f["TerminatorClass"]) == ("My-Start", "My-End", "My-Term")
    assert f["MiddleLabelsClass"] == "Cable-Jumper-Middle Label"           # empty there: constant
    assert (f["LineStyle"], f["MarkerStart"], f["MarkerStart_Angle"], f["MarkerEnd"]) == ("5", "3", "90", "1")


def test_insert_reuses_stale_outputs_skips_occupied_ones_and_existing_pairs(fake_vs):
    d, h, m = pdoc(fake_vs)
    box = "uuid-%d" % h["box"]
    c1 = d.add(86, "CableObject", {"CableType": "JumperCable", "StartObjectUUID": box,
                                   "EndObjectUUID": "uuid-%d" % h["l6"]}, (0, 0, 0), "Lampen")
    d.objects[h["box"]]["fields"]["OutputUUID1"] = "uuid-%d" % c1
    d.objects[h["box"]]["fields"]["OutputUUID2"] = "uuid-999999"
    out = m.insert_power_cables(sel(h, "box", "l1", "l2"))
    assert [c["socket"] for c in out["cables"]] == [2, 3]
    assert d.objects[h["box"]]["fields"]["OutputUUID1"] == "uuid-%d" % c1     # untouched
    assert d.objects[h["box"]]["fields"]["OutputUUID2"] == out["created"][0]
    assert out["distributor"]["before"]["OutputUUID2"] == "uuid-999999"
    # the same call again: pairs exist now, nothing more is drawn
    again = m.insert_power_cables(sel(h, "box", "l1", "l2"))
    assert again["created"] == [] and again["distributor"] is None and len(d.cables()) == 3


def test_insert_manual_daisy_chain(fake_vs):
    d, h, m = pdoc(fake_vs)
    out = m.insert_power_cables(sel(h, "box", "l1", "l2", "l3"), mode="manual",
                                assignments=[{"socket": 4, "lamps": ["uuid-%d" % h["l2"], "uuid-%d" % h["l1"]]}])
    f0, f1 = (d.objects[c]["fields"] for c in d.cables())
    assert f0["StartObjectUUID"] == "uuid-%d" % h["box"] and f0["EndObjectUUID"] == "uuid-%d" % h["l2"]
    assert f1["StartObjectUUID"] == "uuid-%d" % h["l2"] and f1["EndObjectUUID"] == "uuid-%d" % h["l1"]
    bf = d.objects[h["box"]]["fields"]
    assert bf["OutputUUID4"] == out["created"][0] and bf["OutputUUID1"] == ""      # only the first cable
    assert bf["FixtureAt_4_UnitNumber"] == "2"                                      # first lamp of the socket
    assert [d.objects[h[k]]["fields"]["Circuit Number"] for k in ("l1", "l2", "l3")] == ["Output 4", "Output 4", ""]
    assert out["unassigned"] == ["uuid-%d" % h["l3"]]


def test_insert_rolls_back_cables_and_fields_when_a_cable_fails(fake_vs):
    d, h, m = pdoc(fake_vs)
    d.fail_on_cable = 3
    with pytest.raises(RuntimeError, match="no cable"):
        m.insert_power_cables(sel(h, "box", "l1", "l2", "l3"))
    assert d.cables() == []
    bf = d.objects[h["box"]]["fields"]
    assert all(bf[k] == "" for k in bf if k.startswith(("OutputUUID", "FixtureAt_")) and "Position" not in k)
    assert bf["FixtureAt_1_Position"] == ""
    assert all(d.objects[h["l%d" % i]]["fields"]["Circuit Number"] == "" for i in (1, 2, 3))
    assert d.active_layer == "Lampen"


def test_insert_puts_cables_on_the_layer_of_the_plug_box(fake_vs):
    d, h, m = pdoc(fake_vs)
    d.objects[h["box"]]["layer"] = "Truss"
    m.insert_power_cables(sel(h, "box", "l1", "l2"))
    assert [d.objects[c]["layer"] for c in d.cables()] == ["Truss", "Truss"]
    assert d.active_layer == "Lampen"


def test_insert_errors_come_from_the_plan(fake_vs):
    d, h, m = pdoc(fake_vs)
    with pytest.raises(ValueError, match="connector"):
        m.insert_power_cables(sel(h, "box", "l1"), connector=" ")
    with pytest.raises(ValueError, match="free sockets"):
        m.insert_power_cables(sel(h, *ALL), sockets=3)
    assert d.cables() == []


def test_cable_overview_groups_a_jumper_strand_under_the_plug_box(fake_vs):
    d, h, m = pdoc(fake_vs)
    m.insert_power_cables(sel(h, "box", "l1", "l2"), mode="manual",
                          assignments=[{"socket": 1, "lamps": ["uuid-%d" % h["l1"], "uuid-%d" % h["l2"]]}])
    m._dim_to_doc = lambda text: float(str(text).replace(",", ".").replace("m", "") or 0)
    out = m.list_cables()
    assert len(out["strands"]) == 1
    s = out["strands"][0]
    assert s["cable_type"] == "JumperCable" and s["distributor"]["label"] == "HAN-16 6-way Plugbox"
    assert s["output"] == 1 and len(s["cables"]) == 2 and s["lamp_count"] == 2


# ---- the tool (real vwlib behind a fake executor) ----------------------------------------

class Exec:
    def __init__(self, m):
        self.m, self.calls, self.refreshed = m, [], []

    def __call__(self, fn, **kw):
        self.calls.append((fn, kw))
        if fn == "refresh_objects":
            self.refreshed.append(kw["uuids"])
            return {"reset": len(kw["uuids"])}
        return getattr(self.m, fn)(**kw)


@pytest.fixture
def tool(fake_vs, tmp_path, monkeypatch):
    d, h, m = pdoc(fake_vs)
    ex = Exec(m)
    for mod in (app, generic, spotlight):
        monkeypatch.setattr(mod, "vw", ex)
    journal = Journal(tmp_path / "j.jsonl")
    monkeypatch.setattr(app, "get_journal", lambda: journal)
    required = []
    monkeypatch.setattr(spotlight.app, "require_document", lambda doc: required.append(doc))
    ex.required, ex.journal, ex.d, ex.h = required, journal, d, h
    return ex


def test_dry_run_plans_and_writes_nothing(tool):
    out = spotlight.vw_insert_power_cables(uuids=sel(tool.h, *ALL), mode="right", dry_run=True)
    assert [c[0] for c in tool.calls] == ["plan_power_cables"]
    assert tool.calls[0][1] == {"uuids": sel(tool.h, *ALL), "mode": "right", "assignments": None, "sockets": None}
    assert tool.required == [] and tool.journal._load() == [] and not tool.d.cables()
    assert out["written"] is False and len(out["cables"]) == 6 and "created" not in out


def test_write_journals_everything_and_revert_restores_it(tool):
    d, h = tool.d, tool.h
    out = spotlight.vw_insert_power_cables(uuids=sel(h, "box", "l1", "l2"), mode="center", document="Plot.vwx")
    assert tool.required == ["Plot.vwx"] and out["written"] is True and len(out["created"]) == 2
    assert tool.refreshed == [out["created"]]
    (entry,) = tool.journal._load()
    ops = entry["ops"] if "ops" in entry else entry["calls"]
    assert [o["op"] for o in ops] == ["created", "created", "fields", "fields", "fields"]
    assert ops[2]["record"] == "DistributorObject" and ops[3]["record"] == "Lighting Device"
    bf = d.objects[h["box"]]["fields"]
    assert bf["OutputUUID1"] == out["created"][0]
    r = generic.vw_revert_last()
    assert r["reverted_tool"] == "vw_insert_power_cables"
    assert d.cables() == []
    assert bf["OutputUUID1"] == "" and bf["FixtureAt_1_Position"] == ""
    assert d.objects[h["l1"]]["fields"]["Circuit Number"] == "" and d.objects[h["l2"]]["fields"]["Circuit Number"] == ""


def test_nothing_to_draw_is_not_journaled(tool):
    h = tool.h
    spotlight.vw_insert_power_cables(uuids=sel(h, "box", "l1"), document="Plot.vwx")
    n = len(tool.journal._load())
    out = spotlight.vw_insert_power_cables(uuids=sel(h, "box", "l1"), document="Plot.vwx")
    assert out["written"] is False and out["created"] == [] and len(tool.journal._load()) == n


def test_manual_without_assignments_is_refused_before_any_job_but_a_dry_run_reads_the_selection(tool):
    with pytest.raises(ToolError, match="assignments"):
        spotlight.vw_insert_power_cables(mode="manual")
    assert tool.calls == []
    out = spotlight.vw_insert_power_cables(uuids=sel(tool.h, *ALL), mode="manual", dry_run=True)
    assert out["written"] is False and out["cables"] == [] and out["assignment"] == []
    assert len(out["lamps"]) == 6 and len(out["unassigned"]) == 6 and out["total_length_m"] == 0
    assert tool.calls[-1][1]["assignments"] == [] and not tool.d.cables()


# ---- connector from the document -----------------------------------------------------------

def jumper(d, h, connector, **extra):
    return d.add(86, "CableObject", {"CableType": "JumperCable", "StartConector": connector,
                                     "StartObjectUUID": "x", "EndObjectUUID": "y", **extra},
                 (0, 0, 0), "Lampen")


def test_plan_lists_the_connectors_of_the_documents_power_cables_most_used_first(fake_vs):
    d, h, m = pdoc(fake_vs)
    for c in ("powerCON TRUE1", "CEE 7/7", "powerCON TRUE1", "", "powerCON TRUE1"):
        jumper(d, h, c)
    d.add(86, "CableObject", {"CableType": "DataCable", "StartConector": "XLR5M"}, (0, 0, 0), "Lampen")
    out = m.plan_power_cables(sel(h, "box", "l1"))
    assert out["connectors"] == [{"name": "powerCON TRUE1", "count": 3}, {"name": "CEE 7/7", "count": 1}]
    assert out["connector_default"] == "powerCON TRUE1"


def test_plan_without_power_cables_has_no_connector_default(fake_vs):
    d, h, m = pdoc(fake_vs)
    out = m.plan_power_cables(sel(h, "box", "l1"))
    assert out["connectors"] == [] and out["connector_default"] is None


def test_data_plan_lists_the_data_cable_connectors_with_the_same_keys(fake_vs):
    d, h, m = pdoc(fake_vs)
    for c in ("XLR5M", "XLR3M", "XLR5M"):
        d.add(86, "CableObject", {"CableType": "DataCable", "StartConector": c}, (0, 0, 0), "Lampen")
    jumper(d, h, "CEE 7/7")
    out = m.plan_data_cables(sel(h, "l1", "l2"))
    assert out["connectors"] == [{"name": "XLR5M", "count": 2}, {"name": "XLR3M", "count": 1}]
    assert out["connector_default"] == "XLR5M"


def test_insert_without_connector_takes_the_most_used_one_of_the_document(fake_vs):
    d, h, m = pdoc(fake_vs)
    for c in ("powerCON TRUE1", "powerCON TRUE1", "CEE 7/7"):
        jumper(d, h, c)
    out = m.insert_power_cables(sel(h, "box", "l1"))
    f = d.objects[d.cables()[-1]]["fields"]
    assert f["StartConector"] == "powerCON TRUE1" and f["EndConnector"] == "powerCON TRUE1"
    assert out["connector"] == "powerCON TRUE1"


def test_insert_without_connector_and_without_power_cables_uses_schuko(fake_vs):
    d, h, m = pdoc(fake_vs)
    m.insert_power_cables(sel(h, "box", "l1"))
    assert d.objects[d.cables()[-1]]["fields"]["StartConector"] == "CEE 7/7"


def test_insert_with_explicit_connector_overrides_the_document_and_is_stripped(fake_vs):
    d, h, m = pdoc(fake_vs)
    jumper(d, h, "powerCON TRUE1")
    m.insert_power_cables(sel(h, "box", "l1"), connector="  Custom 16A ")
    assert d.objects[d.cables()[-1]]["fields"]["StartConector"] == "Custom 16A"


def test_style_comes_from_a_jumper_with_the_same_connector_else_any_jumper(fake_vs):
    d, h, m = pdoc(fake_vs)
    jumper(d, h, "CEE 7/7", StartLabelsClass="Schuko-Start")
    jumper(d, h, "powerCON TRUE1", StartLabelsClass="True1-Start")
    m.insert_power_cables(sel(h, "box", "l1"), connector="powerCON TRUE1")
    assert d.objects[d.cables()[-1]]["fields"]["StartLabelsClass"] == "True1-Start"
    m.insert_power_cables(sel(h, "box", "l2"), connector="CEE 7/7")
    assert d.objects[d.cables()[-1]]["fields"]["StartLabelsClass"] == "Schuko-Start"
    m.insert_power_cables(sel(h, "box", "l3"), connector="Other")      # no match: first jumper of the document
    assert d.objects[d.cables()[-1]]["fields"]["StartLabelsClass"] == "Schuko-Start"


def test_tool_passes_a_missing_connector_through_as_none_so_the_document_decides(tool):
    spotlight.vw_insert_power_cables(uuids=sel(tool.h, "box", "l1"), document="Plot.vwx")
    fn, kw = [c for c in tool.calls if c[0] == "insert_power_cables"][0]
    assert kw["connector"] is None
    spotlight.vw_insert_power_cables(uuids=sel(tool.h, "box", "l2"), connector="powerCON TRUE1",
                                     document="Plot.vwx")
    assert [c for c in tool.calls if c[0] == "insert_power_cables"][1][1]["connector"] == "powerCON TRUE1"


def test_tool_refuses_an_empty_connector_before_any_job(tool):
    with pytest.raises(ToolError, match="connector"):
        spotlight.vw_insert_power_cables(uuids=sel(tool.h, "box", "l1"), connector="  ", document="Plot.vwx")
    assert tool.calls == []
