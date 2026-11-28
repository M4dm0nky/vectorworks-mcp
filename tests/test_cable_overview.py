"""vw_list_cables: cable_overview (pure), list_cables against a fake document, tool."""
import pytest
from mcp.server.mcpserver.exceptions import ToolError  # noqa: F401

from test_cables import CableDoc, plot, uu, doc  # noqa: F401
from test_dimension import load  # noqa: F401
from test_dimension import load_doc  # noqa: F401
from vwmcp import app
from vwmcp.tools import generic, spotlight

SPL = "spl"


def cable(uuid, start, end, length, part=None, stock=0.0, ctype="DataCable", spare=0.3, ids=""):
    return {"uuid": uuid, "cable_type": ctype, "start": start, "end": end, "length_m": length,
            "spare_m": spare, "parts_total_m": stock,
            "used_parts": ("%s : 1" % part) if part else "", "part_ids": ids,
            "start_connector": "XLR5M", "end_connector": "XLR5M"}


OBJECTS = {SPL: {"kind": "distributor", "label": "5-Pin DMX Splitter 4 Way", "position": ""}}
OBJECTS.update({"l%d" % i: {"kind": "lamp", "label": str(i), "position": "LX 1"} for i in range(1, 7)})

REAL = [
    cable("c4", "l4", "l5", 2.292, "5 Pin DMX 3m", 3.0),          # deliberately shuffled
    cable("c2", "l1", "l2", 1.8359, "5 Pin DMX 3m", 3.0),
    cable("c1", SPL, "l1", 1.1339, "5 Pin DMX 1,5m", 1.5),
    cable("c5", "l5", "l6", 1.9019, "5 Pin DMX 3m", 3.0),
    cable("c3", "l2", "l3", 1.623, "5 Pin DMX 2m", 2.0),
    cable("c0", SPL, "l4", 3.6983, "5 Pin DMX 5m", 5.0),
]
OUTPUTS = {SPL: {"c1": 1, "c0": 2}}


def test_real_case_gives_two_strands_in_output_order(fake_vs):
    m = load(fake_vs)
    out = m.cable_overview(REAL, OBJECTS, OUTPUTS)
    s1, s2 = out["strands"]
    assert [s["output"] for s in out["strands"]] == [1, 2]
    assert s1["distributor"] == {"uuid": SPL, "label": "5-Pin DMX Splitter 4 Way"}
    assert [c["uuid"] for c in s1["cables"]] == ["c1", "c2", "c3"]
    assert [c["uuid"] for c in s2["cables"]] == ["c0", "c4", "c5"]
    assert [(c["start_label"], c["end_label"]) for c in s1["cables"]] == [
        ("5-Pin DMX Splitter 4 Way", "1"), ("1", "2"), ("2", "3")]
    assert s1["cables"][0]["parts"] == [{"name": "5 Pin DMX 1,5m", "count": 1}]
    assert s1["lamp_count"] == 3 and s2["lamp_count"] == 3
    assert s1["measured_m"] == pytest.approx(4.5928) and s1["stock_m"] == pytest.approx(6.5)
    assert s2["measured_m"] == pytest.approx(7.8922) and s2["stock_m"] == pytest.approx(11.0)
    assert s1["cable_type"] == "DataCable"
    assert out["cable_count"] == 6 and out["without_part"] == 0
    assert out["measured_m"] == pytest.approx(12.485) and out["stock_m"] == pytest.approx(17.5)


def test_part_totals_use_natural_order(fake_vs):
    m = load(fake_vs)
    out = m.cable_overview(REAL, OBJECTS, OUTPUTS)
    assert out["parts"] == [
        {"cable_type": "DataCable", "name": "5 Pin DMX 1,5m", "count": 1},
        {"cable_type": "DataCable", "name": "5 Pin DMX 2m", "count": 1},
        {"cable_type": "DataCable", "name": "5 Pin DMX 3m", "count": 3},
        {"cable_type": "DataCable", "name": "5 Pin DMX 5m", "count": 1}]
    big = [cable("a", "l1", "l2", 1, "Cab 10m", 10), cable("b", "l2", "l3", 1, "Cab 2m", 2)]
    names = [p["name"] for p in m.cable_overview(big, OBJECTS, {})["parts"]]
    assert names == ["Cab 2m", "Cab 10m"]


def test_cables_not_on_any_output_come_last_in_their_distributor(fake_vs):
    m = load(fake_vs)
    cs = [cable("x", SPL, "l1", 1), cable("y", SPL, "l4", 1), cable("z", SPL, "l5", 1)]
    out = m.cable_overview(cs, OBJECTS, {SPL: {"y": 3}})
    assert [s["cables"][0]["uuid"] for s in out["strands"]] == ["y", "x", "z"]
    assert [s["output"] for s in out["strands"]] == [3, None, None]


def test_strands_are_ordered_by_distributor_label_first(fake_vs):
    m = load(fake_vs)
    objs = dict(OBJECTS, spl2={"kind": "distributor", "label": "Zeta Box", "position": ""})
    cs = [cable("y", "spl2", "l4", 1), cable("x", SPL, "l1", 1)]
    out = m.cable_overview(cs, objs, {SPL: {"x": 1}, "spl2": {"y": 1}})
    assert [s["distributor"]["label"] for s in out["strands"]] == ["5-Pin DMX Splitter 4 Way", "Zeta Box"]


def test_loose_strand_after_the_splitter_strands(fake_vs):
    m = load(fake_vs)
    cs = [cable("a", "l5", "l6", 2, "P", 3.0), cable("c1", SPL, "l1", 1, "P", 1.5),
          cable("b", "l6", "l3", 1.5, "P", 2.0)]
    out = m.cable_overview(cs, OBJECTS, {SPL: {"c1": 1}})
    assert len(out["strands"]) == 2
    loose = out["strands"][1]
    assert loose["distributor"] is None and loose["output"] is None
    assert [c["uuid"] for c in loose["cables"]] == ["a", "b"] and loose["lamp_count"] == 3


def test_cable_without_part_is_counted_and_listed_empty(fake_vs):
    m = load(fake_vs)
    cs = [cable("a", SPL, "l1", 1.1), cable("b", "l1", "l2", 1.0, "P 3m", 3.0)]
    out = m.cable_overview(cs, OBJECTS, {SPL: {"a": 1}})
    assert out["without_part"] == 1
    assert out["strands"][0]["cables"][0]["parts"] == []
    assert out["parts"] == [{"cable_type": "DataCable", "name": "P 3m", "count": 1}]
    assert out["strands"][0]["stock_m"] == pytest.approx(3.0)


def test_cycle_terminates_and_every_cable_is_in_exactly_one_strand(fake_vs):
    m = load(fake_vs)
    cs = [cable("a", "l1", "l2", 1), cable("b", "l2", "l3", 1), cable("c", "l3", "l1", 1)]
    out = m.cable_overview(cs, OBJECTS, {})
    seen = [c["uuid"] for s in out["strands"] for c in s["cables"]]
    assert sorted(seen) == ["a", "b", "c"] and out["cable_count"] == 3


def test_missing_objects_are_question_marks(fake_vs):
    m = load(fake_vs)
    out = m.cable_overview([cable("a", "gone1", "gone2", 1)], {}, {})
    c = out["strands"][0]["cables"][0]
    assert c["start_label"] == "?" and c["end_label"] == "?"
    assert c["start_uuid"] == "gone1" and out["strands"][0]["lamp_count"] == 0


def test_mixed_cable_types_stay_in_separate_strands(fake_vs):
    m = load(fake_vs)
    cs = [cable("d1", SPL, "l1", 1, "P", 1.5), cable("p1", "l1", "l2", 1, "Pw", 2.0, ctype="PowerCable"),
          cable("d2", "l1", "l2", 1, "P", 1.5)]
    out = m.cable_overview(cs, OBJECTS, {SPL: {"d1": 1}})
    by_type = [(s["cable_type"], [c["uuid"] for c in s["cables"]]) for s in out["strands"]]
    assert ("DataCable", ["d1", "d2"]) in by_type and ("PowerCable", ["p1"]) in by_type
    assert {(p["cable_type"], p["name"]) for p in out["parts"]} == {("DataCable", "P"), ("PowerCable", "Pw")}


@pytest.mark.parametrize("raw,expected", [
    ("", []),
    ("5 Pin DMX 3m : 1", [("5 Pin DMX 3m", 1)]),
    ("5 Pin DMX 1,5m : 2", [("5 Pin DMX 1,5m", 2)]),
    ("5 Pin DMX 3m : 1; 5 Pin DMX 2m : 2", [("5 Pin DMX 3m", 1), ("5 Pin DMX 2m", 2)]),
    ("5 Pin DMX 3m : 1, 5 Pin DMX 1,5m : 2", [("5 Pin DMX 3m", 1), ("5 Pin DMX 1,5m", 2)]),
    ("A : 1\nB : 3", [("A", 1), ("B", 3)]),
    ("Plain cable", [("Plain cable", 1)]),
    ("A : 1, B", [("A", 1), ("B", 1)]),
])
def test_used_parts_parsing_is_tolerant(fake_vs, raw, expected):
    m = load(fake_vs)
    c = cable("a", "l1", "l2", 1)
    c["used_parts"] = raw
    out = m.cable_overview([c], OBJECTS, {})
    got = [(p["name"], p["count"]) for p in out["strands"][0]["cables"][0]["parts"]]
    assert got == expected
    assert out["strands"][0]["cables"][0]["used_parts"] == raw


# ---- list_cables against a fake document ---------------------------------------------

def cable_doc(fake_vs):
    d = CableDoc(fake_vs)
    h = plot(d)
    m = load_doc(fake_vs, d, real_dim=True)      # the real dimension-string parser
    ids = {k: "uuid-%d" % v for k, v in h.items()}

    def add_cable(a, b, length, parts="", total="0", ctype="DataCable"):
        return d.add(86, "CableObject", {
            "CableType": ctype, "StartConector": "XLR5M", "EndConnector": "XLR5M",
            "StartObjectUUID": ids[a], "EndObjectUUID": ids[b], "Length": length,
            "Spare": "3,000000000000000e-01m", "LengthPartsTotal": total, "UsedParts": parts,
            "UsedPartsOrdered": ""}, (0, 0, 0), "Lampen")
    c1 = add_cable("s", "l1", "1,133900000000000e00m", "5 Pin DMX 1,5m : 1", "1,500000000000000e00m")
    c2 = add_cable("l1", "l2", "1,835900000000000e00m")
    d.objects[h["s"]]["fields"]["OutputUUID2"] = "uuid-%d" % c1
    return d, h, m, ids, (c1, c2)


def test_list_cables_reads_the_document(fake_vs):
    d, h, m, ids, (c1, c2) = cable_doc(fake_vs)
    out = m.list_cables()
    assert out["document"] == "Plot.vwx"
    assert out["cable_count"] == 2 and out["without_part"] == 1
    s = out["strands"][0]
    assert s["output"] == 2 and s["distributor"]["label"] == "Splitter A"
    assert [c["end_label"] for c in s["cables"]] == ["1", "2"]
    first = s["cables"][0]
    assert first["length_m"] == pytest.approx(1.1339) and first["spare_m"] == pytest.approx(0.3)
    assert first["parts_total_m"] == pytest.approx(1.5)
    assert first["parts"] == [{"name": "5 Pin DMX 1,5m", "count": 1}]
    assert s["lamp_count"] == 2


def test_list_cables_is_read_only(fake_vs):
    d, h, m, ids, _ = cable_doc(fake_vs)
    before = {k: dict(o["fields"]) for k, o in d.objects.items()}
    m.list_cables()
    assert {k: dict(o["fields"]) for k, o in d.objects.items()} == before
    assert d.resets == [] and d.poly == []


def test_list_cables_position_filter_and_marker_is_not_a_lamp(fake_vs):
    d, h, m, ids, _ = cable_doc(fake_vs)
    d.objects[h["l1"]]["fields"]["Position"] = "LX 9"
    d.objects[h["l2"]]["fields"]["Position"] = "LX 9"
    assert m.list_cables(position="LX 1")["strands"] == []
    assert len(m.list_cables(position="LX 9")["strands"]) == 1
    # a marker as the end of a cable: kind other, not counted
    c = d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": ids["l2"],
                                  "EndObjectUUID": ids["z"], "Length": "1,000000000000000e00m",
                                  "UsedParts": ""}, (0, 0, 0), "Lampen")
    out = m.list_cables(position="LX 9")
    assert out["strands"][0]["lamp_count"] == 2 and out["cable_count"] == 3


def test_list_cables_ignores_missing_objects(fake_vs):
    d, h, m, ids, _ = cable_doc(fake_vs)
    d.add(86, "CableObject", {"CableType": "DataCable", "StartObjectUUID": "uuid-9999",
                              "EndObjectUUID": "", "Length": ""}, (0, 0, 0), "Lampen")
    out = m.list_cables()
    assert out["cable_count"] == 3


# ---- the tool -----------------------------------------------------------------------------

OVERVIEW = {"document": "Plot.vwx", "strands": [], "parts": [], "without_part": 0,
            "cable_count": 0, "measured_m": 0.0, "stock_m": 0.0}


def test_tool_passes_the_position_and_is_read_only(monkeypatch):
    calls = []

    def fake(fn, **kw):
        calls.append((fn, kw))
        return dict(OVERVIEW)
    for mod in (app, generic, spotlight):
        monkeypatch.setattr(mod, "vw", fake)
    required = []
    monkeypatch.setattr(spotlight.app, "require_document", lambda d: required.append(d))
    out = spotlight.vw_list_cables()
    assert calls == [("list_cables", {"position": None})] and out["document"] == "Plot.vwx"
    spotlight.vw_list_cables(position="LX 1")
    assert calls[-1] == ("list_cables", {"position": "LX 1"})
    assert required == []
