# Changelog

Releases are tagged after a live-tested batch, not after every commit.
Dates are the day the batch was verified inside Vectorworks.

## Unreleased

Cable styles

- `vw_insert_data_cables` and `vw_insert_power_cables` set a cable plug-in style on every
  cable (new parameter `style`; else the document's style for the cable type and connector;
  "Data XLR5-XLR5" / "Jumper Schuko" / "Jumper Powercon True1" are imported when missing, first
  from the user's NYX distributor library, then from Vectorworks' Cable.vwx style library). The connector comes from the style, so Spotlight finds the stock cable: in VW 2026
  DMX stock parts want "XLR5", the old default "XLR5M" got none. `connector` of the data tool is
  now optional. Results carry `cable_style`, `style_imported`, `connector`; an imported style is
  removed again by `vw_revert_last`. Live 2026-11-28 on VW 2026 German (test26.vwx): DMX cable
  with "Data XLR5-XLR5" -> "5 Pin DMX 5m", TRUE1 jumper with the user's "Jumper Powercon True1"
  -> "TRUE1 Jumper 1,5m", both reverted.

Cables in Vectorworks 2026

- Splitters and plug boxes that are plain symbols work as distributors (the only non-lamp
  symbol selected, or the one with device type "Distributor").
- Hand-drawn cables without `StartObjectUUID` are matched to their distributor by start point
  (0.05 m or inside its bounding box): occupied sockets (from the lamp's "Output n"), unknown
  sockets reported in `notes`, existing data pairs, `vw_list_cables` strands. Symbols get no
  `OutputUUIDn` writes.
- Socket count also reads "6x" / "12 x"; `distributor.kind` ("plugin" or "symbol") in the power plan.
- Scripted cables get `__StartConnectorUUID` (the "Output n" `ElectricComponent_Output` of the
  plug box's symbol definition). Vectorworks 2026 overwrites the plug box's `OutputUUID1` when a
  scripted cable regenerates, so `vw_insert_power_cables` / `vw_insert_data_cables` re-set the
  intended `OutputUUIDn` table in a follow-up job and report `distributor_outputs_verified` /
  `distributor_outputs_mismatch`; `vw_revert_last` re-applies the distributor fields in a second job.

Windows

- Automatic trigger: with a shortcut assigned to "MCP Run Job" in the workspace and
  named in `VWMCP_HOTKEY` or `~/.vwmcp/hotkey.txt`, the server brings Vectorworks to
  the front, sends the keys with `SendInput` and returns the focus (live on VW 2027
  German, about 0.3 s per job). Silent while a modal dialog (MCP Listen) is open;
  refuses while a modifier key is held. `vwmcp doctor` has a `hotkey` check and a
  real Vectorworks check on Windows. MCP Listen stays the fallback.

Dimensions

- New tool `vw_dimension_position`: linear dimensions for the lamps on one
  truss or position, in three modes (from_start, from_center, chain), one
  revertible step (also removes a class it created). Live-tested on VW 2027
  German with Lighting Pipes; truss runs (via `list_truss`) are supported but
  not yet live-tested; only horizontal axes were verified. Default `stack` 0.6 m suits
  12 pt dimension text at 1:100. `class_name` defaults to the active class. Created
  handles are verified, zero-length dimensions are skipped.
- German decimal-comma dimension fields (truss lengths, pipe `TotalLength`) now parse.
- New tool `vw_measure_position`: the signed distance in metres of every lamp on
  one position from a zero point, written into a Lighting Device field (default
  `User Field 6`; no drawn dimensions). Markers are Lighting Devices on the same
  Position with Symbol Name `Nullpunkt` (zero, at most one) or `Messpunkt`
  (numbered by distance from the zero). `reference` picks the zero or a
  measuring point, `write=False` previews. One revertible step; decimal comma
  follows the document. Patch fields (Channel, UniverseAddress ...) are refused.
  Live 2026-11-28 on VW 2027 German (Windows): preview, write, re-read and
  revert on a 3-piece truss with 6 lamps, one Nullpunkt and two Messpunkte.

Cables

- New tool `vw_insert_power_cables` (live 2026-11-28 on VW 2027 German: mode left on 5 lamps, manual with a daisy chain, stock cables picked, plug box and Circuit Number written, both reverted):
  power cables (Spotlight jumper cables) from the selected plug box to lamps.
  Modes `left`, `right`, `center` (lamps left of the box nearest first, then right
  of it) and `manual` (`assignments`, several lamps on one socket are
  daisy-chained, nearest to the box first). Occupied sockets (a cable still exists)
  are skipped, existing pairs are not drawn again, socket count read from the plug
  box name ("6-way"). Writes the look fields of the document's own jumper cables,
  the plug box's `OutputUUIDn` and `FixtureAt_n_*`, and each lamp's Circuit Number
  ("Output n"), none of which Vectorworks sets for scripted cables. One
  `vw_revert_last` step restores all of it. `dry_run=True` only plans.
- Power connector from the document: `connector` of `vw_insert_power_cables` is now
  optional (`None`: the document's most used power connector, else "CEE 7/7");
  the plans (`plan_power_cables`, `plan_data_cables`, `dry_run`) list `connectors`
  ([{name, count}], most used first) and `connector_default`. The look fields are
  copied from an existing jumper with the same connector first. The name must match
  the document's cable stock exactly.
- New tool `vw_list_cables` (live 2026-11-28 on VW 2027 German: data and power strands, multi-part cables): read-only
  overview of all Spotlight cables grouped into strands (from a splitter output,
  lamp to lamp), with measured length, the stock cable Spotlight picked, a pick
  list of parts and `without_part`. Optional `position` filter.
- New tool `vw_insert_data_cables` (live 2026-11-28 on VW 2027 German: two strands from one splitter, stock cable picked by Spotlight via RebuildCableParts, OutputUUIDn written, revert verified):
  draws DMX data cables (Spotlight `CableObject`) between the selected splitter
  (`DistributorObject`) and lamps, or lamps only. The chain starts at the splitter,
  goes to the nearest lamp end, then lamp to lamp along the truss; without a
  splitter it runs left to right. Cables run up to the truss, along it and down
  again (straight without a truss). Pairs that already have a data cable are
  skipped. The length is written into the cable (Vectorworks does not compute it
  for scripted cables) and a splitter cable is entered into the first free
  `OutputUUIDn`. `dry_run=True` only plans. One `vw_revert_last` step, which also
  clears the splitter output.

Windows: MCP Listen

- `vw_list_documents` works on Windows: it lists the active document only (read
  through the bridge, so MCP Listen must be open; the error says so) instead of
  failing with the macOS-only message. `vw_ping` reports `documents: [active]`
  without a second job. `vw_switch_document` / `vw_open_document` stay macOS-only.

- New menu command **MCP Listen** (`vwmcp_bridge.listen()`). It opens a modal
  dialog whose timer ticks run the queued jobs, so Windows needs no manual
  "MCP Run Job" per request. The dialog shows "Jobs run: N".
- `install-plugin` places the bundled `MCP Listen.vsm` next to `MCP Run Job.vsm`.
  The Run Job copy loaded on 2027; the Listen copy is expected to, not yet
  confirmed on another machine.
- `install-windows.ps1` sets `VWMCP_VW_VERSION` in the Claude Desktop entry
  from `-VwVersion`.
- Windows messages name "MCP Listen" when a request times out.
- Handler hardening: an exception from the handler's own plumbing is caught,
  counted and shown in the label as "Jobs run: N, errors: M (last: ...)".
  Unit-tested with fault injection; also live-tested: the handler caught the
  fault, and the label keeps the error count.
- Live-tested on Windows 11, Vectorworks 2027 (32.1.0, German), 2026-11-27:
  ping 0.1 s with the listener open, 50 pings in 5.5 s without failures,
  writes are regular undo steps (Ctrl+Z works). Still macOS-only:
  `vw_screenshot` and the document tools. Details in
  docs/windows-listener-notes.md.
- `vw_mvr_check`: on a document where `GDTF Fixture Type ID` is 0 on every
  device (seen on Vectorworks 2027, German, Windows) the `gdtf_unlinked`
  check is skipped with one `field_unused` warning instead of flagging every
  linked device; a non-zero id anywhere keeps the old rule. The note stays
  out of `summary` and off empty documents. On the same plot the summary lost
  `gdtf_unlinked: 247` and now reads `{no_gdtf: 26, unpatched: 12, address_overlap: 2,
  no_position: 2, position_without_object: 271}` plus the note. The decision is made on the whole document, also when `position`
  filters the check to one position.
- `vw_list_positions`: new `by_name` list, one summary per Position name
  (device count, instrument types, universes, channel range, unpatched) whether
  or not a position object carries the name. Live on a 273-device plot whose
  positions were names only: 15 entries, e.g. "K C" with 38 devices, universes
  7-16, channels 401-438, `has_object: false`.

## 0.2.1 (2026-11-25), beta

Live-tested on Vectorworks 2027 (32.1.1) for the first time across the
board, and on 2026 (31.7). 61 tools. **Bridge 0.2.1: run `vwmcp
install-plugin` (or `vw_doctor(fix=True)`) and restart Vectorworks once**,
or reload it from a job as described in docs/vs-notes.md.

- Vectorworks 2027: a plug-in object made by a job was not painted until a
  later reset; every creating write now ends with a refresh job and the
  bridge repaints after each write (`BRIDGE_VERSION` 0.2.1). Title block
  fields are written in a follow-up job when the records arrive late.
- Two versions side by side: `vw_screenshot` matched windows by the word
  "Vectorworks" and could capture the other version's window. Fixed.
- `vw_list_documents` lists document tabs behind the front one (they are
  invisible windows); `vw_open_document` opens a .vwx from disk and waits
  for its window, reporting the converted `_v2027` copy of an older file.
- Lifecycle tools from the TDQS review: `vw_rename_layer`, `vw_delete_layer`,
  `vw_rename_class`, `vw_delete_class`, `vw_rotate_objects`,
  `vw_duplicate_objects`, `vw_save_document` (in place; Vectorworks has no
  silent Save As).
- Library imports journal the nested symbols that come along (a hoist's
  hook parts) so `vw_revert_last` removes them too.
- `vw_apply_class_standard` is all-or-nothing and checks the created names;
  the standard's "Soft Goods" class is now "Scenery-Soft Goods" (a record
  format of the old name made Vectorworks create "Soft Goods-2").
- The argument check accepts a colour index for COLOR parameters
  (`SetClPenFore(name, index)` was refused).
- `vw_screenshot`: the Script Errors alert is recognised at the modal level
  too and carries the text of Vectorworks' "Error Output" file; tool-tip
  sized floating windows are no longer listed as in front.
- The job trigger refuses at once while the Script Errors alert is up,
  quoting the Error Output text, instead of waiting out a 15 s claim.
- `vw_set_view(fit=True)` fits every object, as described; it used to fit
  the selection when there was one.
- `vw_mvr_check`: `gdtf_unlinked` for a GDTF name typed into the field
  without a linked fixture type (writing the field links nothing; only the
  Object Info palette's GDTF chooser does).

## 0.2.0 (2026-11-21), beta

Live-tested on Vectorworks 2026 (31.7). 53 tools.

- `vw_insert_hoists` / `vw_list_hoists`: Spotlight hoists (`BrxHoist`) at
  points with ID, location, function, direction and hook height, data
  copied from the hoist symbol's record; inventory with capacities.
- Towers: `vw_insert_truss_run(vertical=True, base_symbol=, top_symbol=)`
  stacks a base plate, pieces stood on end and a spindle into one system.
  `vw_insert_truss_path` takes `fit` (start, center, end) for the gap.
- `vw_insert_truss_path`: L, U and rectangle truss shapes from straights
  and a matching corner piece, one linked system. Truss pieces are now
  placed by their record's start point: the F34 library straights are
  start-based, so `vw_insert_truss_run` used to sit half a piece late with
  them (tool-made DJ truss pieces were centred).

- 50 tools instead of 54: `vw_get_record` / `vw_set_record` read and write a
  plug-in object's parameters when no record is named (replaces
  `vw_get_pio_parameters` / `vw_set_pio_parameters`); `vw_exec_python` takes
  `path` for a script file (replaces `vw_exec_file`); `vw_list_library`
  searches library files or lists one file's resources (replaces
  `vw_list_library_files` / `vw_list_library_resources`). `vw_set_record`'s
  parameter order changed to (uuid, values, record, document) and both record
  tools return {record, fields} / {uuid, record, after}.
- A description on every tool parameter; docstrings say when to use each
  tool, side effects and the result keys.
- Start screen detected by its untitled window; Vectorworks' own dialogs no
  longer count as documents; Lightwright patches back up the export and
  journal the undo from live values.

## 0.1.0 (2026-11-21), beta

First tagged release. Tested on Vectorworks 2026 (Update 3 and 31.7) and
2027 (32.1.1), English Spotlight, macOS. 54 tools.

**Talking to Vectorworks**
- Job folder plus one AppleScript hop into a user-made "MCP Run Job" menu
  command; no SDK, no socket, no in-app polling. The bridge (0.2.0) runs
  inside Vectorworks' own Python.
- Every `vs.*` call is checked inside Vectorworks against a signature table
  (argument count and types) and a safety table (functions known to crash,
  hang, or open a dialog). A bad call returns an error instead of the modal
  "Script Errors" window. Dialog openers need `allow_dialogs=True`.
- Jobs name their document; the bridge refuses to run in another one.
  Jobs are cancelled (and never run late) if Vectorworks does not take them
  within 15 s. Nothing is sent while only the start screen is open, which
  would crash Vectorworks.
- Per-call undo: `vw_revert_last` replays a journal, since Vectorworks
  merges consecutive scripted runs into one Cmd-Z step.
- `vw_lint` checks Python before it is sent (syntax, `vs.*` argument
  counts, deprecated and unsafe calls).

**Spotlight**
- Lighting devices: list, bulk field edits with read-back, reports (CSV or
  JSON), positions, truss inventory, hookup import from a spreadsheet
  export, MVR export pre-flight, Lightwright Data Exchange snapshot and
  patch (with backup and live-value undo).
- Inserts: lighting devices (symbol + Convert to Instrument), truss runs,
  stage decks, steps, ramps, platforms, soft goods, band members, library
  symbols and plug-in objects; class standard and sheet layers with
  viewport and title block.

**Seeing and navigating**
- `vw_screenshot` without touching the app (also shows blocking dialogs and
  menus), pixel-to-drawing mapping, rendered layer images, geometry export.
- Several open documents: list and switch; one server per Vectorworks
  version side by side.

**Setup**
- One-line macOS installer, `vwmcp doctor [--fix]`, `vw_doctor` from
  Claude, Claude Desktop extension bundle (`.mcpb`), a skill with recipes.

Thanks to bgst84 (PO4 fork: lint, revert of raw Python, document tools,
German libraries), seraphinernst4/Keystone (type table, checked `vs`
design), stevenmorgan94 (safety sweep) and Gribiche64 (Lightwright
exchange format). See NOTICE.
