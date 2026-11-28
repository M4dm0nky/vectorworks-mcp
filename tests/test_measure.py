"""vw_measure_position: measure_plan (pure), measure_position (fake vs), formatting, tool."""
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from test_dimension import DimDoc, load, load_doc  # noqa: F401
from vwmcp import app
from vwmcp.journal import Journal
from vwmcp.measure import format_distance
from vwmcp.tools import generic, spotlight

AXIS = ([-4.9, 6.0128], [9.0, 6.0128])
ZERO = {"uuid": "z", "x": -4.646982, "y": 6.012759, "kind": "zero"}
MARKERS = [{"uuid": "m1", "x": -1.646982, "y": 6.012759, "kind": "marker"},
           {"uuid": "m2", "x": 1.353018, "y": 6.012759, "kind": "marker"}]
LAMP_XY = [(-4.043964, 5.892759), (-2.547434, 6.132759), (-1.263851, 5.892759),
           (0.003471, 6.132759), (1.956036, 5.892759), (3.518500, 6.132759)]
LAMPS = [{"uuid": "l%d" % i, "x": x, "y": y, "kind": "lamp", "label": str(i + 1)}
         for i, (x, y) in enumerate(LAMP_XY)]


def by_uuid(out):
    return {r["uuid"]: r for r in out["rows"]}


def test_measure_from_the_zero(fake_vs):
    m = load(fake_vs)
    out = m.measure_plan(*AXIS, [ZERO, *MARKERS, *LAMPS])
    assert out["references"] == ["Nullpunkt", "Messpunkt 1", "Messpunkt 2"]
    assert out["reference"] == "Nullpunkt"
    r = by_uuid(out)
    assert r["z"]["distance"] == pytest.approx(0, abs=1e-9) and r["z"]["label"] == "Nullpunkt"
    assert r["m1"]["distance"] == pytest.approx(3.0, abs=1e-6) and r["m1"]["label"] == "Messpunkt 1"
    assert r["m2"]["distance"] == pytest.approx(6.0, abs=1e-6)
    got = [r["l%d" % i]["distance"] for i in range(6)]
    assert got == pytest.approx([0.603, 2.100, 3.383, 4.650, 6.603, 8.165], abs=1e-3)
    assert r["l0"]["label"] == "1"                       # lamp keeps its own label
    assert [x["distance"] for x in out["rows"]] == sorted(x["distance"] for x in out["rows"])


def test_measure_from_a_marker(fake_vs):
    m = load(fake_vs)
    out = m.measure_plan(*AXIS, [ZERO, *MARKERS, *LAMPS], reference="Messpunkt 1")
    r = by_uuid(out)
    assert r["z"]["distance"] == pytest.approx(-3.0, abs=1e-6)
    assert r["l0"]["distance"] == pytest.approx(-2.397, abs=1e-3)
    assert r["l1"]["distance"] == pytest.approx(-0.900, abs=1e-3)
    assert r["l2"]["distance"] == pytest.approx(0.383, abs=1e-3)
    assert r["m2"]["distance"] == pytest.approx(3.0, abs=1e-6)
    assert r["m1"]["distance"] == pytest.approx(0, abs=1e-9)


def test_zero_at_the_right_end_runs_right_to_left(fake_vs):
    m = load(fake_vs)
    zero = {"uuid": "z", "x": 4.0, "y": 6.0128, "kind": "zero"}
    marker = {"uuid": "m", "x": 1.0, "y": 6.0128, "kind": "marker"}
    lamps = [{"uuid": "a", "x": 3.0, "y": 6.0, "kind": "lamp"},
             {"uuid": "b", "x": -2.0, "y": 6.0, "kind": "lamp"}]
    out = m.measure_plan(*AXIS, [zero, marker, *lamps])
    r = by_uuid(out)
    assert r["m"]["distance"] == pytest.approx(3.0) and r["a"]["distance"] == pytest.approx(1.0)
    assert r["b"]["distance"] == pytest.approx(6.0)
    assert r["a"]["label"] == ""                          # no label key: blank


def test_no_zero_runs_left_to_right_and_has_no_nullpunkt_reference(fake_vs):
    m = load(fake_vs)
    out = m.measure_plan(*AXIS, [*MARKERS, *LAMPS], reference="Messpunkt 1")
    assert out["references"] == ["Messpunkt 1", "Messpunkt 2"]
    assert by_uuid(out)["m2"]["distance"] == pytest.approx(3.0, abs=1e-6)
    with pytest.raises(ValueError, match="'Nullpunkt' not found.*available: Messpunkt 1, Messpunkt 2"):
        m.measure_plan(*AXIS, [*MARKERS, *LAMPS])


def test_axis_given_backwards_gives_the_same_result(fake_vs):
    m = load(fake_vs)
    a = m.measure_plan(*AXIS, [ZERO, *MARKERS, *LAMPS])
    b = m.measure_plan(AXIS[1], AXIS[0], [ZERO, *MARKERS, *LAMPS])
    assert [r["distance"] for r in a["rows"]] == pytest.approx([r["distance"] for r in b["rows"]])


def test_measure_plan_errors(fake_vs):
    m = load(fake_vs)
    with pytest.raises(ValueError, match="'Messpunkt 3' not found.*available: Nullpunkt, Messpunkt 1, Messpunkt 2"):
        m.measure_plan(*AXIS, [ZERO, *MARKERS, *LAMPS], reference="Messpunkt 3")
    with pytest.raises(ValueError, match="more than one Nullpunkt"):
        m.measure_plan(*AXIS, [ZERO, dict(ZERO, uuid="z2"), *LAMPS])
    with pytest.raises(ValueError, match="no lamps"):
        m.measure_plan(*AXIS, [ZERO, *MARKERS])
    with pytest.raises(ValueError, match="no length"):
        m.measure_plan([1, 1], [1, 1], [ZERO, *LAMPS])


# ---- measure_position against the fake document ----------------------------------

def plot(d, with_zero=True):
    d.add(86, "TrussItem", {"TrussSystem": "LX 1", "PositionName": "LX 1", "Length": "10", "Symbol": "T",
                            "Type": "", "ItemType": "", "Weight": "0", "C_START_UUID": ""},
          (0.0, 5.0, 6.0), "Truss", size=(10.0, 0.3, 0.3))
    devs = [(-4.0, "Nullpunkt", "") if with_zero else None, (-1.0, "Messpunkt", ""),
            (-3.0, "Fresnel", "1"), (1.5, "Fresnel", "2"), (4.0, "Fresnel", "3")]
    for x, sym, unit in filter(None, devs):
        d.add(86, "Lighting Device", {"Position": "LX 1", "Symbol Name": sym, "Unit Number": unit,
                                      "Channel": unit, "Inst Type": "Par" if unit else ""},
              (x, 5.0, 5.8), "Lampen")
    d.add(86, "Lighting Device", {"Position": "LX 2", "Symbol Name": "Fresnel", "Unit Number": "9"},
          (0, 0, 0), "Lampen")


def doc_with(fake_vs, comma=False, with_zero=True):
    d = DimDoc(fake_vs)
    plot(d, with_zero)
    m = load_doc(fake_vs, d)
    fake_vs.Num2Str = lambda places, v: ("%.*f" % (places, v)).replace(".", "," if comma else ".")
    return m


def test_measure_position_reads_and_converts_to_metres(fake_vs):
    m = doc_with(fake_vs)
    fake_vs.GetUnits = lambda: (0, 0, 0, 25.4, "mm", "mm2")  # document units: millimetres
    out = m.measure_position("LX 1")
    assert out["document"] == "Plot.vwx" and out["position"] == "LX 1"
    assert out["reference"] == "Nullpunkt" and out["references"] == ["Nullpunkt", "Messpunkt 1"]
    assert out["decimal_comma"] is False and "truss run" in out["axis_source"]
    rows = {r["label"]: r for r in out["rows"]}
    assert set(out["rows"][0]) == {"uuid", "kind", "label", "unit_number", "inst_type", "distance"}
    # the fake positions are in "metres" but the document says mm: factor 0.001
    assert rows["Messpunkt 1"]["distance"] == pytest.approx(3.0 * 0.001)
    assert rows["3"]["distance"] == pytest.approx(8.0 * 0.001)
    assert rows["1"]["inst_type"] == "Par" and rows["1"]["kind"] == "lamp"
    assert len(out["rows"]) == 5                              # the LX 2 lamp is not measured


def test_measure_position_reports_a_decimal_comma_and_other_errors(fake_vs):
    m = doc_with(fake_vs, comma=True)
    assert m.measure_position("LX 1")["decimal_comma"] is True
    with pytest.raises(LookupError, match="no truss run or position object"):
        m.measure_position("LX 7")
    with pytest.raises(ValueError, match="not found on this position"):
        m.measure_position("LX 1", reference="Messpunkt 4")


# ---- formatting ---------------------------------------------------------------------

@pytest.mark.parametrize("value,decimals,comma,expected", [
    (3.0, 2, False, "3.00"), (3.0, 2, True, "3,00"), (-2.3974, 2, True, "-2,40"),
    (8.1649, 3, False, "8.165"), (2.5, 0, False, "2"), (3.5, 0, False, "4"),
    (-0.001, 2, True, "0,00"), (-0.0, 2, False, "0.00"), (0.0004, 4, False, "0.0004"),
    (12.34567, 4, True, "12,3457"),
])
def test_format_distance(value, decimals, comma, expected):
    assert format_distance(value, decimals, comma) == expected


# ---- the tool -----------------------------------------------------------------------

ROWS = [
    {"uuid": "z", "kind": "zero", "label": "Nullpunkt", "unit_number": "", "inst_type": "", "distance": 0.0},
    {"uuid": "l1", "kind": "lamp", "label": "1", "unit_number": "1", "inst_type": "Par", "distance": 0.6034},
    {"uuid": "l2", "kind": "lamp", "label": "2", "unit_number": "2", "inst_type": "Par", "distance": -0.001},
]
READ_DATA = {"document": "Plot.vwx", "position": "LX 1", "reference": "Nullpunkt",
             "references": ["Nullpunkt"], "axis_source": "truss run LX 1", "decimal_comma": True,
             "rows": ROWS}


class FakeVW:
    def __init__(self, applied_wrong=False):
        self.calls, self.wrong = [], applied_wrong

    def __call__(self, fn, **kw):
        self.calls.append((fn, kw))
        if fn == "measure_position":
            return READ_DATA
        if fn == "set_lighting_device_fields":
            return {"document": "Plot.vwx", "devices": [
                {"uuid": u["uuid"], "before": {"User Field 6": "alt"}} for u in kw["updates"]]}
        if fn == "read_devices":
            shown = {"z": "0,00", "l1": "0,60", "l2": "0,00"}
            if self.wrong:
                shown["l1"] = "x"
            return [{"uuid": u, "User Field 6": shown[u]} for u in kw["uuids"]]
        if fn == "current_document":
            return "Plot.vwx"
        if fn == "revert":
            return {"document": "Plot.vwx", "reverted": len(kw["ops"])}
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
    f.required, f.journal = required, journal
    return f


def test_preview_writes_nothing_and_records_no_journal_entry(fake):
    out = spotlight.vw_measure_position("LX 1", write=False)
    assert [c[0] for c in fake.calls] == ["measure_position"]
    assert fake.required == [] and fake.journal._load() == []
    assert out["written"] is False and out["count"] == 3 and out["field"] == "User Field 6"
    assert [r["value"] for r in out["rows"]] == ["0,00", "0,60", "0,00"]     # no "-0,00"
    assert out["rows"][1]["distance"] == 0.6 and "not_applied" not in out["rows"][1]


def test_write_journals_fields_ops_and_reverts(fake):
    out = spotlight.vw_measure_position("LX 1", document="Plot.vwx")
    assert out["written"] is True and fake.required == ["Plot.vwx"]
    fn, kw = next(c for c in fake.calls if c[0] == "set_lighting_device_fields")
    assert kw["updates"][1] == {"uuid": "l1", "fields": {"User Field 6": "0,60"}}
    assert len(kw["updates"]) == 3                                           # zero and markers too
    r = generic.vw_revert_last()
    assert r["reverted_tool"] == "vw_measure_position"
    assert fake.calls[-1][1]["ops"][0] == {"op": "fields", "uuid": "z", "record": "Lighting Device",
                                           "before": {"User Field 6": "alt"}}
    assert len(fake.calls[-1][1]["ops"]) == 3


def test_write_reports_values_the_re_read_does_not_confirm(fake):
    fake.wrong = True
    out = spotlight.vw_measure_position("LX 1", document="Plot.vwx")
    assert out["rows"][1]["not_applied"] == {"User Field 6": {"requested": "0,60", "actual": "x"}}
    assert "not_applied" not in out["rows"][0]


@pytest.mark.parametrize("field", ["Position", "Symbol Name", "UniverseAddress", "Universe",
                                   "DMX Address", "Channel", "Unit Number"])
def test_forbidden_fields_are_refused_before_any_job(fake, field):
    with pytest.raises(ToolError, match="patch or identity data"):
        spotlight.vw_measure_position("LX 1", field=field, document="Plot.vwx")
    assert fake.calls == []
