"""VW 2026 hijack of the plug box's OutputUUID1 (live 2026-11-28, 31.7 German): when a scripted
cable regenerates, Vectorworks writes that cable's uuid into the DistributorObject's OutputUUID1,
whatever socket it sits on. A separate follow-up job that only sets OutputUUIDn and resets the
plug box sticks. Also: a cable's __StartConnectorUUID is the uuid of the ElectricComponent_Output
named "Output n" inside the distributor's symbol definition."""
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from test_cables import CableDoc, plot, uu
from test_cables_2026 import sdoc
from test_dimension import load_doc
from vwmcp import app
from vwmcp.journal import Journal
from vwmcp.tools import generic, spotlight

SYM = "HAN-16 6-way Plugbox Symbol"
SPLIT_SYM = "5-Pin DMX Splitter Symbol"


class HDoc(CableDoc):
    """CableDoc plus symbol definitions (GetObject / FInSymDef / NextObj) and, with
    hijack=True, the 2026 effect: resetting a CableObject writes its uuid into OutputUUID1
    of `hijack_box`."""

    def __init__(self, vs):
        super().__init__(vs)
        self.symdefs, self.hijack, self.hijack_box = {}, False, None
        vs.GetObject = lambda name: self.symdefs.get(name, (0,))[0]
        vs.FInSymDef = lambda sd: self.objects[sd]["children"][0] if self.objects[sd]["children"] else 0
        vs.NextObj = self._next_obj
        vs.ResetObject = self._reset
        vs.ReDrawAll = lambda: None

    def add_symdef(self, name, outputs):
        """outputs: [(record Name, connector)]; plus one input. Returns the child handles."""
        kids = [self.add(86, "ElectricComponent_Input", {"Name": "Input"}, (0, 0, 0), "")]
        for out_name, conn in outputs:
            kids.append(self.add(86, "ElectricComponent_Output", {"Name": out_name, "Connector": conn},
                                 (0, 0, 0), ""))
        sd = self.add(16, "", {}, (0, 0, 0), "")
        self.objects[sd]["children"] = kids
        self.symdefs[name] = (sd,)
        for k in kids:
            self.objects[k]["parent"] = sd
        return kids

    def _next_obj(self, h):
        sibs = self.objects[self.objects[h]["parent"]]["children"]
        i = sibs.index(h)
        return sibs[i + 1] if i + 1 < len(sibs) else 0

    def _reset(self, h):
        self.resets.append(h)
        if self.hijack and self.objects[h]["pio"] == "CableObject":
            self.objects[self.hijack_box]["fields"]["OutputUUID1"] = "uuid-%d" % h


def power_doc(fake_vs, symbol=SYM, names=None):
    d = HDoc(fake_vs)
    h = plot(d, with_splitter=False)
    fields = {"Name": "HAN-16 6-way Plugbox", **{"OutputUUID%d" % n: "" for n in range(1, 17)}}
    if symbol:
        fields["Symbol"] = symbol
        names = names or [("Output %d" % n, "NAC3FX-W and NAC3MX-W") for n in range(1, 7)]
        h["kids"] = d.add_symdef(symbol, names)
    h["box"] = d.add(86, "DistributorObject", fields, (-3.27, 5.73, 0.025), "Lampen")
    for i in range(1, 7):
        d.objects[h["l%d" % i]]["fields"].update({"UniverseAddress": "0/0", "Circuit Number": "",
                                                  "Dimmer": "", "Inst Type": "Fresnel"})
    d.hijack_box = h["box"]
    return d, h, load_doc(fake_vs, d)


def data_doc(fake_vs):
    d = HDoc(fake_vs)
    h = plot(d, with_splitter=False)
    h["skids"] = d.add_symdef(SPLIT_SYM, [("Output %d" % n, "XLR5F") for n in range(1, 5)])
    h["s"] = d.add(86, "DistributorObject", {"Name": "Splitter A", "Symbol": SPLIT_SYM,
                                             **{"OutputUUID%d" % n: "" for n in range(1, 17)}},
                   (-3.3369, 6.1578, 0.025), "Lampen")
    d.hijack_box = h["s"]
    return d, h, load_doc(fake_vs, d)


def kid(h, n, key="kids"):
    return "uuid-%d" % h[key][n]         # index 0 is the input; Output n is kids[n]


# ---- _output_component_uuids ------------------------------------------------------------------

def test_output_components_by_name(fake_vs):
    d, h, m = power_doc(fake_vs)
    assert m._output_component_uuids(h["box"]) == dict((n, kid(h, n)) for n in range(1, 7))


def test_output_names_match_case_insensitively_and_in_any_order(fake_vs):
    d, h, m = power_doc(fake_vs, names=[("output 2", "x"), ("OUTPUT  1", "x")])
    assert m._output_component_uuids(h["box"]) == {2: kid(h, 1), 1: kid(h, 2)}


def test_unnamed_outputs_fall_back_to_the_order_of_appearance(fake_vs):
    d, h, m = power_doc(fake_vs, names=[("A", "x"), ("B", "x"), ("C", "x")])
    assert m._output_component_uuids(h["box"]) == {1: kid(h, 1), 2: kid(h, 2), 3: kid(h, 3)}


def test_no_symbol_or_unknown_symbol_gives_an_empty_dict(fake_vs):
    d, h, m = power_doc(fake_vs, symbol="")
    assert m._output_component_uuids(h["box"]) == {}
    d.objects[h["box"]]["fields"]["Symbol"] = "not in the document"
    assert m._output_component_uuids(h["box"]) == {}


# ---- __StartConnectorUUID ----------------------------------------------------------------------

def test_power_cables_carry_the_output_component_uuid_of_their_socket(fake_vs):
    d, h, m = power_doc(fake_vs)
    m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="left")
    c1, c2 = d.cables()
    assert d.objects[c1]["fields"]["__StartConnectorUUID"] == kid(h, 1)
    assert d.objects[c2]["fields"]["__StartConnectorUUID"] == kid(h, 2)


def test_a_daisy_chained_cable_gets_no_start_connector(fake_vs):
    d, h, m = power_doc(fake_vs)
    m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="manual",
                          assignments=[{"socket": 3, "lamps": ["uuid-%d" % h["l1"], "uuid-%d" % h["l2"]]}])
    c1, c2 = d.cables()
    assert d.objects[c1]["fields"]["__StartConnectorUUID"] == kid(h, 3)
    assert "__StartConnectorUUID" not in d.objects[c2]["fields"]


def test_without_a_symbol_the_field_is_left_alone(fake_vs):
    d, h, m = power_doc(fake_vs, symbol="")
    m.insert_power_cables(uu(h, "box", "l1"), mode="left")
    assert "__StartConnectorUUID" not in d.objects[d.cables()[0]]["fields"]


def test_data_cable_from_a_splitter_carries_its_output_component(fake_vs):
    d, h, m = data_doc(fake_vs)
    d.objects[h["s"]]["fields"]["OutputUUID1"] = "uuid-999999"          # stale: slot 1 is free
    d.objects[h["s"]]["fields"]["OutputUUID2"] = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "")
    m.insert_data_cables(uu(h, "s", "l1", "l2"))
    first = d.cables()[-2]
    assert d.objects[first]["fields"]["__StartConnectorUUID"] == kid(h, 1, "skids")
    assert "__StartConnectorUUID" not in d.objects[d.cables()[-1]]["fields"]


def test_data_cable_to_the_third_output_uses_that_component(fake_vs):
    d, h, m = data_doc(fake_vs)
    for n in (1, 2):
        d.objects[h["s"]]["fields"]["OutputUUID%d" % n] = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "")
    m.insert_data_cables(uu(h, "s", "l1"))
    assert d.objects[d.cables()[-1]]["fields"]["__StartConnectorUUID"] == kid(h, 3, "skids")


# ---- the expected table ------------------------------------------------------------------------

def test_power_expected_table_keeps_the_occupant_of_slot_1(fake_vs):
    d, h, m = power_doc(fake_vs)
    hand = d.add(86, "CableObject", {"CableType": "JumperCable", "StartObjectUUID": "uuid-%d" % h["box"],
                                     "EndObjectUUID": "uuid-%d" % h["l6"]}, (-3.27, 5.73, 0.0), "Lampen")
    d.objects[h["box"]]["fields"]["OutputUUID1"] = "uuid-%d" % hand
    d.objects[h["box"]]["fields"]["OutputUUID4"] = "uuid-424242"         # stale entry stays as it was
    out = m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="left")
    c1, c2 = d.cables()[-2:]
    assert out["distributor_outputs_expected"] == {"1": "uuid-%d" % hand, "2": "uuid-%d" % c1,
                                                   "3": "uuid-%d" % c2, "4": "uuid-424242"}
    assert out["distributor"]["before"]["OutputUUID1"] == "uuid-%d" % hand     # slot 1 journaled


def test_data_expected_table_and_journaled_slots(fake_vs):
    d, h, m = data_doc(fake_vs)
    hand = d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    d.objects[h["s"]]["fields"]["OutputUUID1"] = "uuid-%d" % hand
    out = m.insert_data_cables(uu(h, "s", "l1"))
    c = d.cables()[-1]
    assert out["distributor_outputs_expected"] == {"1": "uuid-%d" % hand, "2": "uuid-%d" % c}
    assert out["distributor_outputs_before"] == {"OutputUUID1": "uuid-%d" % hand, "OutputUUID2": ""}
    assert out["distributor"] == {"uuid": "uuid-%d" % h["s"], "field": "OutputUUID2", "before": ""}


def test_no_expected_table_for_a_symbol_distributor(fake_vs):
    d, h, m = sdoc(fake_vs)
    assert "distributor_outputs_expected" not in m.insert_power_cables(uu(h, "box", "l1"), mode="left")


# ---- fix_distributor_outputs -------------------------------------------------------------------

def test_fix_writes_exactly_what_is_given_resets_the_box_once_and_rereads(fake_vs):
    d, h, m = power_doc(fake_vs)
    f = d.objects[h["box"]]["fields"]
    f.update({"OutputUUID1": "uuid-777", "OutputUUID2": "uuid-5"})
    out = m.fix_distributor_outputs("uuid-%d" % h["box"], {"1": "uuid-1", "2": "", "3": "uuid-3"})
    assert out["before"] == {"1": "uuid-777", "2": "uuid-5", "3": ""}
    assert out["after"] == {"1": "uuid-1", "2": "", "3": "uuid-3"}
    assert (f["OutputUUID1"], f["OutputUUID2"], f["OutputUUID3"]) == ("uuid-1", "", "uuid-3")
    assert d.resets == [h["box"]]


def test_read_distributor_outputs(fake_vs):
    d, h, m = power_doc(fake_vs)
    d.objects[h["box"]]["fields"]["OutputUUID2"] = "uuid-5"
    assert m.read_distributor_outputs("uuid-%d" % h["box"], ["1", "2"]) == {"1": "", "2": "uuid-5"}


# ---- the tools ---------------------------------------------------------------------------------

class XExec:
    """Fake executor over the real vwlib; refresh_objects is real (its resets are the deferred
    regen that hijacks OutputUUID1 in 2026)."""

    def __init__(self, m):
        self.m, self.calls = m, []
        self.after_revert = None

    def __call__(self, fn, **kw):
        self.calls.append(fn)
        out = getattr(self.m, fn)(**kw)
        if fn == "revert" and self.after_revert:
            self.after_revert()
        return out

    def count(self, fn):
        return self.calls.count(fn)


def wire(monkeypatch, tmp_path, m):
    ex = XExec(m)
    for mod in (app, generic, spotlight):
        monkeypatch.setattr(mod, "vw", ex)
    journal = Journal(tmp_path / "j.jsonl")
    monkeypatch.setattr(app, "get_journal", lambda: journal)
    monkeypatch.setattr(spotlight.app, "require_document", lambda doc: None)
    ex.journal = journal
    return ex


def box_fields(d, h, key="box"):
    return d.objects[h[key]]["fields"]


def test_without_the_follow_up_the_2026_hijack_overwrites_slot_1(fake_vs):
    """Red proof of the fake: the plain insert plus the deferred regen loses the hand cable."""
    d, h, m = power_doc(fake_vs)
    d.hijack = True
    hand = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    box_fields(d, h)["OutputUUID1"] = hand
    out = m.insert_power_cables(uu(h, "box", "l1", "l2"), mode="left")
    m.refresh_objects(out["created"])
    assert box_fields(d, h)["OutputUUID1"] != hand


def test_power_tool_restores_the_table_after_the_hijack_and_verifies(fake_vs, tmp_path, monkeypatch):
    d, h, m = power_doc(fake_vs)
    d.hijack = True
    ex = wire(monkeypatch, tmp_path, m)
    hand = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    box_fields(d, h)["OutputUUID1"] = hand
    out = spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1", "l2"), mode="left", document="Plot.vwx")
    c1, c2 = out["created"]
    f = box_fields(d, h)
    assert (f["OutputUUID1"], f["OutputUUID2"], f["OutputUUID3"]) == (hand, c1, c2)
    assert out["distributor_outputs_verified"] is True and out["distributor_outputs_mismatch"] == {}
    assert ex.calls.index("refresh_objects") < ex.calls.index("fix_distributor_outputs") \
        < ex.calls.index("read_distributor_outputs")
    assert not any("Plugbox-Ausg" in n for n in out["notes"])


def test_power_tool_reports_a_mismatch_without_raising(fake_vs, tmp_path, monkeypatch):
    d, h, m = power_doc(fake_vs)
    d.hijack = True
    wire(monkeypatch, tmp_path, m)
    m.fix_distributor_outputs = lambda distributor, outputs: {"before": {}, "after": {}}   # does not stick
    hand = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    box_fields(d, h)["OutputUUID1"] = hand
    out = spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1", "l2"), mode="left", document="Plot.vwx")
    assert out["distributor_outputs_verified"] is False
    assert out["distributor_outputs_mismatch"] == {"1": [hand, out["created"][-1]]}
    assert "Plugbox-Ausgänge stimmen nach dem Neuaufbau nicht (Vectorworks 2026)" in out["notes"]
    assert out["written"] is True


def test_a_failing_follow_up_job_is_reported_not_raised(fake_vs, tmp_path, monkeypatch):
    d, h, m = power_doc(fake_vs)
    wire(monkeypatch, tmp_path, m)

    def boom(distributor, outputs):
        raise ToolError("timeout")
    m.fix_distributor_outputs = boom
    out = spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1"), mode="left", document="Plot.vwx")
    assert out["distributor_outputs_verified"] is False and out["written"] is True
    assert any("Plugbox-Ausg" in n for n in out["notes"])


def test_revert_restores_the_distributor_and_reapplies_it_in_a_second_job(fake_vs, tmp_path, monkeypatch):
    d, h, m = power_doc(fake_vs)
    d.hijack = True
    ex = wire(monkeypatch, tmp_path, m)
    hand = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    box_fields(d, h)["OutputUUID1"] = hand
    spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1", "l2"), mode="left", document="Plot.vwx")
    (entry,) = ex.journal._load()
    ops = entry["ops"] if "ops" in entry else entry["calls"]
    dist = next(o for o in ops if o.get("record") == "DistributorObject")
    assert dist["before"]["OutputUUID1"] == hand and dist["before"]["OutputUUID2"] == ""

    # the deferred regen after the revert job hijacks slot 1 again
    ex.after_revert = lambda: box_fields(d, h).update(OutputUUID1="uuid-hijacked")
    ex.calls.clear()
    r = generic.vw_revert_last()
    f = box_fields(d, h)
    assert [c for c in ex.calls if c != "current_document"] == ["revert", "reapply_fields"]
    assert (f["OutputUUID1"], f["OutputUUID2"], f["OutputUUID3"]) == (hand, "", "")
    assert d.cables() == [int(hand[5:])] and r["distributor_reapplied"] == 1


def test_data_tool_restores_the_table_and_verifies(fake_vs, tmp_path, monkeypatch):
    d, h, m = data_doc(fake_vs)
    d.hijack = True
    ex = wire(monkeypatch, tmp_path, m)
    hand = "uuid-%d" % d.add(86, "CableObject", {}, (0, 0, 0), "Lampen")
    box_fields(d, h, "s")["OutputUUID1"] = hand
    out = spotlight.vw_insert_data_cables(uuids=uu(h, "s", "l1", "l2"), document="Plot.vwx")
    f = box_fields(d, h, "s")
    assert (f["OutputUUID1"], f["OutputUUID2"]) == (hand, out["created"][0])
    assert out["distributor_outputs_verified"] is True
    (entry,) = ex.journal._load()
    ops = entry["ops"] if "ops" in entry else entry["calls"]
    dist = next(o for o in ops if o["op"] == "fields")
    assert dist["before"] == {"OutputUUID1": hand, "OutputUUID2": ""}


def test_symbol_distributor_skips_the_follow_up(fake_vs, tmp_path, monkeypatch):
    d, h, m = sdoc(fake_vs)
    fake_vs.ReDrawAll = lambda: None
    ex = wire(monkeypatch, tmp_path, m)
    out = spotlight.vw_insert_power_cables(uuids=uu(h, "box", "l1", "l2"), mode="left", document="Plot.vwx")
    assert out["written"] is True and "distributor_outputs_verified" not in out
    assert "fix_distributor_outputs" not in ex.calls and "read_distributor_outputs" not in ex.calls
    ex.calls.clear()
    generic.vw_revert_last()
    assert "reapply_fields" not in ex.calls


def test_no_distributor_no_follow_up(fake_vs, tmp_path, monkeypatch):
    d, h, m = power_doc(fake_vs)
    ex = wire(monkeypatch, tmp_path, m)
    out = spotlight.vw_insert_data_cables(uuids=uu(h, "l1", "l2"), document="Plot.vwx")
    assert out["written"] is True and "distributor_outputs_verified" not in out
    assert "fix_distributor_outputs" not in ex.calls
