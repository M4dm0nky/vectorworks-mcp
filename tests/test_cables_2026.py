"""Cable tools in Vectorworks 2026 (live findings 2026-11-28): the splitter is a plain symbol
(type 15), the plug box a DistributorObject or a plain symbol, and a hand-drawn cable has an
empty StartObjectUUID but starts on the distributor."""
import pytest

from test_cables import CableDoc, plot, uu
from test_dimension import load, load_doc
from test_power_cables import Exec
from vwmcp import app
from vwmcp.journal import Journal
from vwmcp.tools import generic, spotlight

SPLITTER_XY = (-3.3369, 6.1578, 0.025)
BOX_XY = (-3.27, 5.73, 0.025)


def sdoc(fake_vs, box="symbol", box_name="6x PCT 1"):
    """2026-style plot: symbol splitter, plug box (symbol or DistributorObject), six lamps."""
    d = CableDoc(fake_vs)
    h = plot(d, with_splitter=False)
    fake_vs.GetSymName = lambda hh: d.objects[hh].get("symname", "")

    def hb(hh):
        o = d.objects[hh]
        return ((o["xyz"][0] - o["size"][0] / 2, o["xyz"][1] - o["size"][1] / 2),
                (o["xyz"][0] + o["size"][0] / 2, o["xyz"][1] + o["size"][1] / 2))
    fake_vs.GetBBox = hb
    h["s"] = d.add(15, "", {}, SPLITTER_XY, "Lampen", size=(0.2, 0.1, 0.1))
    d.objects[h["s"]]["symname"] = "5-Pin DMX Splitter 4 Way"
    if box == "symbol":
        h["box"] = d.add(15, "", {}, BOX_XY, "Lampen", size=(0.4, 0.2, 0.1))
        d.objects[h["box"]]["symname"] = box_name
    else:
        h["box"] = d.add(86, "DistributorObject", {"Name": box_name,
                                                   **{"OutputUUID%d" % n: "" for n in range(1, 9)}},
                         BOX_XY, "Lampen", size=(0.4, 0.2, 0.1))
    for i in range(1, 7):
        d.objects[h["l%d" % i]]["fields"].update({"UniverseAddress": "0/0", "Circuit Number": "",
                                                  "Dimmer": "", "Inst Type": "Fresnel"})
    m = load_doc(fake_vs, d)
    return d, h, m


def hand_cable(d, h, start_xy, end_key, cable_type="JumperCable", start_uuid=""):
    return d.add(86, "CableObject", {"CableType": cable_type, "StartObjectUUID": start_uuid,
                                     "EndObjectUUID": "uuid-%d" % h[end_key], "Length": "1"},
                 (start_xy[0], start_xy[1], start_xy[2]), "Lampen")


def circuit(d, h, key, text):
    d.objects[h[key]]["fields"]["Circuit Number"] = text


NOTE = "1 Kabel an der Plugbox ohne bekannten Steckplatz"


# ---- socket count, used parts ----------------------------------------------------------------

@pytest.mark.parametrize("name,symbol,expected", [
    ("6x PCT 1", "", 6), ("12 x Schuko", "", 12), ("PCT 1 6x", "", 6), ("Box", "8X", 8),
    ("HAN-16 6-way Plugbox", "", 6), ("Cable 2x16", "", 16), ("0x Box", "", 16), ("Plugbox", "", 16),
])
def test_socket_count_reads_n_x(fake_vs, name, symbol, expected):
    assert load(fake_vs)._socket_count(name, symbol) == expected


def test_used_parts_ignores_the_trailing_separator(fake_vs):
    m = load(fake_vs)
    assert m._parse_used_parts("TRUE1 Jumper 3m : 1; ") == [{"name": "TRUE1 Jumper 3m", "count": 1}]
    assert m._parse_used_parts("; ;") == []


# ---- classification ----------------------------------------------------------------------------

def test_a_selected_symbol_is_the_distributor_and_other_objects_stay_ignored(fake_vs):
    d, h, m = sdoc(fake_vs)
    d.selected = [h[k] for k in ("box", "l1", "z", "wall")]
    items, ignored, _by, n_dist, _pos = m._cable_objects(None, "Plugbox")
    assert n_dist == 1
    assert items[0]["kind"] == "distributor" and items[0]["label"] == "6x PCT 1"
    assert items[0]["source"] == "symbol"
    assert {i["type"] for i in ignored} == {"Nullpunkt", "Polygon"}


def test_a_distributor_object_has_source_plugin(fake_vs):
    d, h, m = sdoc(fake_vs, box="plugin")
    items = m._cable_objects(uu(h, "box", "l1"), "Plugbox")[0]
    assert items[0]["source"] == "plugin"


def test_two_symbols_are_an_error_naming_the_candidates(fake_vs):
    d, h, m = sdoc(fake_vs)
    with pytest.raises(ValueError, match=r"exactly one plug box.*6x PCT 1.*5-Pin DMX Splitter"):
        m.plan_power_cables(uu(h, "box", "s", "l1"))
    with pytest.raises(ValueError, match=r"select exactly one splitter or none.*6x PCT 1"):
        m.plan_data_cables(uu(h, "box", "s", "l1"))


def test_with_several_symbols_the_one_with_device_type_distributor_wins(fake_vs):
    d, h, m = sdoc(fake_vs)
    fake_vs.GetRField = (lambda orig: lambda hh, rec, f: "Distributor"
                         if (hh, rec, f) == (h["s"], "EntEquipUniversal", "Device Type")
                         else orig(hh, rec, f))(fake_vs.GetRField)
    m = load_doc(fake_vs, d)
    items, ignored, _by, n_dist, _pos = m._cable_objects(uu(h, "box", "s", "l1"))
    assert n_dist == 1 and [i["label"] for i in items if i["kind"] == "distributor"] == [
        "5-Pin DMX Splitter 4 Way"]
    assert any(i["uuid"] == "uuid-%d" % h["box"] for i in ignored)
    out = m.plan_data_cables(uu(h, "box", "s", "l1", "l2"))
    assert out["selection"]["distributors"] == 1


# ---- power plan, plug box as symbol ------------------------------------------------------------

def test_power_plan_for_a_symbol_plug_box(fake_vs):
    d, h, m = sdoc(fake_vs)
    out = m.plan_power_cables(uu(h, "box", "l1", "l2", "l3"))
    assert out["distributor"] == {"uuid": "uuid-%d" % h["box"], "label": "6x PCT 1", "sockets": 6,
                                  "used": [], "kind": "symbol"}
    assert [a["socket"] for a in out["assignment"]] == [1, 2, 3]
    assert m.plan_power_cables(uu(h, "box", "l1"), sockets=4)["distributor"]["sockets"] == 4


def test_occupancy_comes_from_the_circuit_number_of_the_end_lamp(fake_vs):
    d, h, m = sdoc(fake_vs)
    c = hand_cable(d, h, BOX_XY, "l5")                      # empty StartObjectUUID, starts on the box
    circuit(d, h, "l5", "Output 1")
    hand_cable(d, h, (50.0, 50.0, 0.0), "l6")                # far away: not the plug box's
    circuit(d, h, "l6", "Output 2")
    out = m.plan_power_cables(uu(h, "box", "l1", "l2"))
    assert out["distributor"]["used"] == [{"socket": 1, "cable_uuid": "uuid-%d" % c, "lamps": ["5"]}]
    assert [a["socket"] for a in out["assignment"]] == [2, 3]
    assert NOTE not in out["notes"]


def test_a_cable_with_an_unknown_socket_is_reported_and_blocks_nothing(fake_vs):
    d, h, m = sdoc(fake_vs)
    hand_cable(d, h, BOX_XY, "l5")                          # lamp 5 has no "Output n"
    out = m.plan_power_cables(uu(h, "box", "l1", "l2"))
    assert out["distributor"]["used"] == []
    assert [a["socket"] for a in out["assignment"]] == [1, 2]
    assert NOTE in out["notes"]


def test_a_start_in_the_bbox_or_with_the_symbol_uuid_belongs_to_the_box(fake_vs):
    d, h, m = sdoc(fake_vs)
    c1 = hand_cable(d, h, (BOX_XY[0] + 0.15, BOX_XY[1] - 0.09, 0.0), "l5")   # inside 0.4 x 0.2
    circuit(d, h, "l5", "Output 3")
    c2 = hand_cable(d, h, (80.0, 80.0, 0.0), "l6", start_uuid="uuid-%d" % h["box"])
    circuit(d, h, "l6", "Output 4")
    out = m.plan_power_cables(uu(h, "box", "l1"))
    assert [(u["socket"], u["cable_uuid"]) for u in out["distributor"]["used"]] == [
        (3, "uuid-%d" % c1), (4, "uuid-%d" % c2)]


def test_a_start_within_five_centimetres_of_the_insertion_point_counts(fake_vs):
    d, h, m = sdoc(fake_vs)
    d.objects[h["box"]]["size"] = [0.0, 0.0, 0.0]            # no area: only the 0.05 m rule can match
    hand_cable(d, h, (BOX_XY[0] + 0.04, BOX_XY[1], 0.0), "l5")
    hand_cable(d, h, (BOX_XY[0] + 0.06, BOX_XY[1], 0.0), "l6")
    assert NOTE in m.plan_power_cables(uu(h, "box", "l1"))["notes"]


def test_insert_writes_no_distributor_fields_for_a_symbol(fake_vs):
    d, h, m = sdoc(fake_vs)
    d.selected = [h["l1"], h["wall"]]
    out = m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="left")
    assert len(d.cables()) == 2 and out["distributor"] is None
    assert d.objects[h["box"]]["fields"] == {} and h["box"] not in d.resets
    f = d.objects[d.cables()[0]]["fields"]
    assert f["StartObjectUUID"] == "uuid-%d" % h["box"] and f["CableType"] == "JumperCable"
    assert [d.objects[h["l%d" % i]]["fields"]["Circuit Number"] for i in (1, 2)] == ["Output 1", "Output 2"]
    assert len(out["lamps_written"]) == 2 and d.selected == [h["l1"], h["wall"]]


def test_second_run_sees_the_sockets_the_first_run_filled(fake_vs):
    d, h, m = sdoc(fake_vs)
    m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="left")
    again = m.plan_power_cables(uu(h, "box", "l3"))
    assert [u["socket"] for u in again["distributor"]["used"]] == [1, 2]
    assert [a["socket"] for a in again["assignment"]] == [3]


def test_tool_journals_no_distributor_op_for_a_symbol(fake_vs, tmp_path, monkeypatch):
    d, h, m = sdoc(fake_vs)
    ex = Exec(m)
    for mod in (app, generic, spotlight):
        monkeypatch.setattr(mod, "vw", ex)
    journal = Journal(tmp_path / "j.jsonl")
    monkeypatch.setattr(app, "get_journal", lambda: journal)
    monkeypatch.setattr(spotlight.app, "require_document", lambda doc: None)
    spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1", "l2"), mode="left", document="Plot.vwx")
    (entry,) = journal._load()
    ops = entry["ops"] if "ops" in entry else entry["calls"]
    assert [o["op"] for o in ops] == ["created", "created", "fields", "fields"]
    assert all(o["record"] == "Lighting Device" for o in ops[2:])


# ---- power plan, plug box as DistributorObject with a hand cable --------------------------------

def test_distributor_object_counts_a_hand_cable_without_output_uuid(fake_vs):
    d, h, m = sdoc(fake_vs, box="plugin", box_name="HAN-16 6-way Plugbox")
    c = hand_cable(d, h, BOX_XY, "l5")
    circuit(d, h, "l5", "Output 2")
    hand_cable(d, h, BOX_XY, "l6")                           # lamp 6 without circuit: unknown socket
    out = m.plan_power_cables(uu(h, "box", "l1", "l2"))
    assert out["distributor"]["kind"] == "plugin" and out["distributor"]["sockets"] == 6
    assert out["distributor"]["used"] == [{"socket": 2, "cable_uuid": "uuid-%d" % c, "lamps": ["5"]}]
    assert [a["socket"] for a in out["assignment"]] == [1, 3]
    assert NOTE in out["notes"]


def test_distributor_object_output_uuid_and_position_rule_do_not_double_count(fake_vs):
    d, h, m = sdoc(fake_vs, box="plugin")
    c = hand_cable(d, h, BOX_XY, "l5", start_uuid="uuid-%d" % h["box"])
    d.objects[h["box"]]["fields"]["OutputUUID1"] = "uuid-%d" % c
    out = m.plan_power_cables(uu(h, "box", "l1"))
    assert [u["socket"] for u in out["distributor"]["used"]] == [1]
    assert NOTE not in out["notes"]


def test_distributor_object_insert_still_writes_its_fields(fake_vs):
    d, h, m = sdoc(fake_vs, box="plugin")
    out = m.insert_power_cables(uu(h, "box", "l1"), mode="left")
    assert d.objects[h["box"]]["fields"]["OutputUUID1"] == out["created"][0]
    assert out["distributor"]["uuid"] == "uuid-%d" % h["box"]


# ---- data cables -------------------------------------------------------------------------------

def test_data_cables_from_a_symbol_splitter_write_no_output_fields(fake_vs):
    d, h, m = sdoc(fake_vs)
    out = m.insert_data_cables(uu(h, "s", "l1", "l2"))
    assert len(out["created"]) == 2 and out["distributor"] is None
    assert d.objects[h["s"]]["fields"] == {} and h["s"] not in d.resets
    f = d.objects[d.cables()[0]]["fields"]
    assert f["StartObjectUUID"] == "uuid-%d" % h["s"] and f["CableType"] == "DataCable"


def test_existing_data_pair_from_a_hand_cable_on_the_splitter_is_detected(fake_vs):
    d, h, m = sdoc(fake_vs)
    hand_cable(d, h, SPLITTER_XY, "l1", cable_type="DataCable")
    out = m.plan_data_cables(uu(h, "s", "l1", "l2"))
    assert [c["exists"] for c in out["cables"]] == [True, False]
    assert any("already" in n for n in out["notes"])
    d2, h2, m2 = sdoc(fake_vs)
    hand_cable(d2, h2, SPLITTER_XY, "l1", cable_type="JumperCable")      # a power cable is no data cable
    assert [c["exists"] for c in m2.plan_data_cables(uu(h2, "s", "l1"))["cables"]] == [False]


# ---- overview ------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["symbol", "plugin"])
def test_overview_starts_a_strand_at_the_distributor_with_the_output_from_the_circuit(fake_vs, kind):
    d, h, m = sdoc(fake_vs, box=kind)
    hand_cable(d, h, BOX_XY, "l1")
    circuit(d, h, "l1", "Output 3")
    c2 = hand_cable(d, h, (-4.0, 5.9, 0.0), "l2", start_uuid="uuid-%d" % h["l1"])
    hand_cable(d, h, BOX_XY, "l4")                           # circuit empty: output None
    m._dim_to_doc = lambda text: float(str(text).replace(",", ".").replace("m", "") or 0)
    out = m.list_cables()
    assert len(out["strands"]) == 2
    s3 = next(s for s in out["strands"] if s["output"] == 3)
    assert s3["distributor"]["uuid"] == "uuid-%d" % h["box"]
    assert len(s3["cables"]) == 2 and s3["cables"][1]["uuid"] == "uuid-%d" % c2
    snone = next(s for s in out["strands"] if s["output"] is None)
    assert snone["distributor"]["uuid"] == "uuid-%d" % h["box"] and snone["lamp_count"] == 1
