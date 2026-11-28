"""Cable plug-in styles (live 2026-11-28, test26.vwx, VW 2026 German): the style decides the
connector and therefore whether Spotlight finds a stock cable. A style is a symbol definition
with sub type 649 holding one CableObject ("Data XLR5-XLR5": DataCable / "XLR5"; "Jumper
Schuko": JumperCable / "CEE 7/7"; the user's "Jumper Powercon True1": JumperCable /
"NAC3FX-W and NAC3MX-W"), often inside a resource folder ("Powercon")."""
import pytest

from test_cables import CableDoc, plot, uu
from test_dimension import load_doc

STYLES = [
    {"name": "Jumper Powercon True1", "cable_type": "JumperCable", "connector": "NAC3FX-W and NAC3MX-W"},
    {"name": "Data XLR5-XLR5", "cable_type": "DataCable", "connector": "XLR5"},
    {"name": "Jumper Schuko", "cable_type": "JumperCable", "connector": "CEE 7/7"},
    {"name": "Data XLR3-XLR3", "cable_type": "DataCable", "connector": "XLR3"},
]


# ---- pick_cable_style (pure) ----------------------------------------------------------

def test_data_cable_takes_the_xlr5_data_style_by_default(fake_vs):
    m = load_doc(fake_vs, CableDoc(fake_vs))
    assert m.pick_cable_style(STYLES, "DataCable")["name"] == "Data XLR5-XLR5"


def test_power_style_matches_the_connector_exactly(fake_vs):
    m = load_doc(fake_vs, CableDoc(fake_vs))
    assert m.pick_cable_style(STYLES, "JumperCable", "CEE 7/7")["name"] == "Jumper Schuko"
    assert m.pick_cable_style(STYLES, "JumperCable", "NAC3FX-W and NAC3MX-W")["name"] == "Jumper Powercon True1"
    assert m.pick_cable_style(STYLES, "JumperCable", "Other") is None


def test_a_named_style_wins_and_an_unknown_name_gives_none(fake_vs):
    m = load_doc(fake_vs, CableDoc(fake_vs))
    assert m.pick_cable_style(STYLES, "DataCable", style="Data XLR3-XLR3")["name"] == "Data XLR3-XLR3"
    assert m.pick_cable_style(STYLES, "DataCable", style="Nope") is None


def test_a_style_of_the_other_cable_type_is_never_picked(fake_vs):
    m = load_doc(fake_vs, CableDoc(fake_vs))
    assert m.pick_cable_style([STYLES[0]], "DataCable") is None


# ---- reading the styles from the document (real data shape) -----------------------------

class StyleDoc(CableDoc):
    """CableDoc plus symbol definitions, resource folders and SetPluginStyle."""

    def __init__(self, vs):
        super().__init__(vs)
        self.symdefs = []        # top level: ("sym", name, subtype, inner) or ("folder", name, [..])
        self.handles = {}
        self.style_set = {}
        self.imports = []
        v = vs
        v.FSymDef = lambda: self._first(self.symdefs)
        v.NextSymDef = lambda h: self._next(h)
        v.FInFolder = lambda h: self._first(self.handles[h][2])
        v.FInSymDef = lambda h: self.handles[h][3]
        v.GetSymDefSubType = lambda h: self.handles[h][2]
        v.GetSDName = lambda h: self.handles[h][1]
        v.SetPluginStyle = self._set_style
        v.GetTypeN = lambda h: (16 if self.handles[h][0] == "sym" else 92) if h in self.handles \
            else self.objects[h]["type"]
        self._parent = {}
        self.in_symdef = set()
        v.ForEachObject = self._for_each_drawing

    def _for_each_drawing(self, cb, criteria):
        """Like Vectorworks: ForEachObject does not look into symbol definitions."""
        def only_drawing(h):
            if h not in self.in_symdef:
                cb(h)
        self._for_each(only_drawing, criteria)

    def cables(self):
        return [h for h in super().cables() if h not in self.in_symdef]

    def style(self, name, cable_type, connector, folder=None):
        inner = self.add(86, "CableObject", {"CableType": cable_type, "StartConector": connector},
                         (0, 0, 0), "Lampen")
        self.objects[inner]["layer"] = None          # lives in the symbol definition, not on a layer
        self.in_symdef.add(inner)
        entry = ("sym", name, 649, inner)
        if folder is None:
            self.symdefs.append(entry)
        else:
            for f in self.symdefs:
                if f[0] == "folder" and f[1] == folder:
                    f[2].append(entry)
                    break
            else:
                self.symdefs.append(("folder", folder, [entry]))
        return inner

    def _first(self, seq):
        return self._handle(seq, 0) if seq else 0

    def _handle(self, seq, i):
        h = 900000 + id(seq[i]) % 100000 + i
        self.handles[h] = seq[i]
        self._parent[h] = (seq, i)
        return h

    def _next(self, h):
        if h not in self._parent:                    # an ordinary object: the doc's own NextObj
            return self._orig_next(h)
        seq, i = self._parent[h]
        return self._handle(seq, i + 1) if i + 1 < len(seq) else 0

    def _set_style(self, h, name):
        self.style_set[h] = name
        return True


def test_styles_are_read_from_the_top_level_and_from_folders(fake_vs):
    d = StyleDoc(fake_vs)
    d.style("Data XLR5-XLR5", "DataCable", "XLR5")
    d.style("Jumper Powercon True1", "JumperCable", "NAC3FX-W and NAC3MX-W", folder="Powercon")
    d.symdefs.append(("sym", "Plain symbol", 0, 0))
    m = load_doc(fake_vs, d)
    d._orig_next = getattr(fake_vs, "NextObj", lambda h: 0)
    fake_vs.NextObj = d._next
    got = sorted(m._cable_styles(), key=lambda s: s["name"])
    assert got == [
        {"name": "Data XLR5-XLR5", "cable_type": "DataCable", "connector": "XLR5"},
        {"name": "Jumper Powercon True1", "cable_type": "JumperCable", "connector": "NAC3FX-W and NAC3MX-W"},
    ]


# ---- the insert tools set the style ------------------------------------------------------

def sdoc(fake_vs, styles=True):
    d = StyleDoc(fake_vs)
    h = plot(d)
    if styles:
        d.style("Data XLR5-XLR5", "DataCable", "XLR5")
        d.style("Jumper Schuko", "JumperCable", "CEE 7/7")
    m = load_doc(fake_vs, d)
    d._orig_next = getattr(fake_vs, "NextObj", lambda h: 0)
    fake_vs.NextObj = d._next
    return d, h, m


def test_data_cables_get_the_data_style_and_its_connector(fake_vs):
    d, h, m = sdoc(fake_vs)
    out = m.insert_data_cables(uu(h, "s", "l1", "l2"))
    assert out["cable_style"] == "Data XLR5-XLR5" and out["connector"] == "XLR5"
    for c in d.cables():
        assert d.style_set[c] == "Data XLR5-XLR5"
        assert d.objects[c]["fields"]["StartConector"] == "XLR5"


def test_without_a_style_in_the_document_the_library_style_is_imported_first(fake_vs, monkeypatch):
    d, h, m = sdoc(fake_vs, styles=False)

    def fake_import(path, name, type_code=16, new_name=None):
        d.imports.append((path, name))
        d.style(name, "DataCable", "XLR5")
        return {"name": name}
    monkeypatch.setattr(m, "import_resource", fake_import)
    out = m.insert_data_cables(uu(h, "s", "l1"), style_library="C:/VW/Cable.vwx")
    assert d.imports == [("C:/VW/Cable.vwx", "Data XLR5-XLR5")]
    assert out["cable_style"] == "Data XLR5-XLR5" and out["style_imported"] == "Data XLR5-XLR5"
    assert d.style_set[d.cables()[0]] == "Data XLR5-XLR5"


def test_without_style_and_library_the_old_connector_is_kept_and_noted(fake_vs):
    d, h, m = sdoc(fake_vs, styles=False)
    out = m.insert_data_cables(uu(h, "s", "l1"))
    assert out["cable_style"] is None and out["connector"] == "XLR5M"
    assert not d.style_set
    assert any("style" in n.lower() for n in out["notes"])


def test_power_cables_get_the_style_of_their_connector_and_skip_the_look_fields(fake_vs):
    d, h, m = sdoc(fake_vs)
    box = d.add(86, "DistributorObject", {"Name": "HAN-16 6-way Plugbox", **{"OutputUUID%d" % n: ""
                                                                            for n in range(1, 17)}},
                (-3.27, 5.73, 0.025), "Lampen")
    out = m.insert_power_cables(["uuid-%d" % box, "uuid-%d" % h["l1"]], connector="CEE 7/7")
    assert out["cable_style"] == "Jumper Schuko"
    c = d.cables()[-1]
    assert d.style_set[c] == "Jumper Schuko"
    assert "LineStyle" not in d.objects[c]["fields"]      # the style draws the look


@pytest.mark.parametrize("connector", ["NAC3FX-W and NAC3MX-W"])
def test_power_without_matching_style_and_no_library_style_keeps_the_look_fields(fake_vs, connector):
    d, h, m = sdoc(fake_vs)
    box = d.add(86, "DistributorObject", {"Name": "HAN-16 6-way Plugbox", **{"OutputUUID%d" % n: ""
                                                                            for n in range(1, 17)}},
                (-3.27, 5.73, 0.025), "Lampen")
    out = m.insert_power_cables(["uuid-%d" % box, "uuid-%d" % h["l1"]], connector=connector,
                                style_library="C:/VW/Cable.vwx")
    assert out["cable_style"] is None
    c = d.cables()[-1]
    assert c not in d.style_set and "LineStyle" in d.objects[c]["fields"]


# ---- several style libraries: the NYX library first, then Vectorworks' Cable.vwx ------------

def library_import(d, files):
    """import_resource stand-in: files = {path: {style name: (cable_type, connector)}}."""
    def fake_import(path, name, type_code=16, new_name=None):
        if name not in files.get(path, {}):
            raise LookupError("%r is not in %s" % (name, path))
        d.imports.append((path, name))
        d.style(name, *files[path][name])
        return {"name": name}
    return fake_import


def test_true1_style_comes_from_the_nyx_library(fake_vs, monkeypatch):
    d, h, m = sdoc(fake_vs, styles=False)
    files = {"NYX.vwx": {"Jumper Powercon True1": ("JumperCable", "NAC3FX-W and NAC3MX-W")},
             "Cable.vwx": {"Jumper Schuko": ("JumperCable", "CEE 7/7")}}
    monkeypatch.setattr(m, "import_resource", library_import(d, files))
    box = d.add(86, "DistributorObject", {"Name": "HAN-16 6-way Plugbox", **{"OutputUUID%d" % n: ""
                                                                            for n in range(1, 17)}},
                (-3.27, 5.73, 0.025), "Lampen")
    out = m.insert_power_cables(["uuid-%d" % box, "uuid-%d" % h["l1"]], connector="NAC3FX-W and NAC3MX-W",
                                style_library=["NYX.vwx", "Cable.vwx"])
    assert out["cable_style"] == "Jumper Powercon True1"
    assert d.imports == [("NYX.vwx", "Jumper Powercon True1")]


def test_a_library_without_the_style_is_skipped_for_the_next_one(fake_vs, monkeypatch):
    d, h, m = sdoc(fake_vs, styles=False)
    files = {"NYX.vwx": {}, "Cable.vwx": {"Data XLR5-XLR5": ("DataCable", "XLR5")}}
    monkeypatch.setattr(m, "import_resource", library_import(d, files))
    out = m.insert_data_cables(uu(h, "s", "l1"), style_library=["NYX.vwx", "Cable.vwx"])
    assert out["cable_style"] == "Data XLR5-XLR5" and d.imports == [("Cable.vwx", "Data XLR5-XLR5")]


def test_no_library_has_the_style_gives_a_note_not_an_error(fake_vs, monkeypatch):
    d, h, m = sdoc(fake_vs, styles=False)
    monkeypatch.setattr(m, "import_resource", library_import(d, {"NYX.vwx": {}, "Cable.vwx": {}}))
    out = m.insert_data_cables(uu(h, "s", "l1"), style_library=["NYX.vwx", "Cable.vwx"])
    assert out["cable_style"] is None and out["style_imported"] is None and out["created"]
    assert any("style" in n.lower() for n in out["notes"])


def test_the_server_lists_the_nyx_library_before_vectorworks_cable_library(monkeypatch):
    from vwmcp.tools import spotlight
    rows = [
        {"library": "vectorworks", "folder": "Entertainment/Power/Kabel Werkzeug (Stile)", "name": "Cable",
         "path": "APP/Cable.vwx"},
        {"library": "vectorworks", "folder": "Entertainment/Power/Kabel Werkzeug", "name": "Data Cable",
         "path": "APP/Data Cable.vwx"},
        {"library": "user", "folder": "Favoriten", "name": "NYX Symbole v2026", "path": "U/NYX Symbole.vwx"},
        {"library": "user", "folder": "Entertainment/Power/Stromverteiler", "name": "eigene_verteiler",
         "path": "U/eigene_verteiler.vwx"},
        {"library": "user", "folder": "Favoriten", "name": "Planköpfe", "path": "U/Planköpfe.vwx"},
    ]
    monkeypatch.setattr(spotlight.library, "find_library_files", lambda q="", limit=50, **kw: rows)
    assert spotlight.find_cable_style_libraries() == [
        "U/eigene_verteiler.vwx",        # name with "verteiler" first
        "U/NYX Symbole.vwx",             # other NYX libraries next
        "APP/Cable.vwx",                 # Vectorworks' style library last; "Data Cable" and Planköpfe never
    ]
