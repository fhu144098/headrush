# headrush — sound-exploration tool for a HeadRush Prime pedal

Python (uv) client for the HeadRush Prime "Remote Editor" API at `http://headrushflexprime.local./`.
The API is undocumented; everything here was reverse-engineered from the web UI bundle
(`/static/js/main.*.js`). Goal and roadmap: [docs/plan.md](docs/plan.md).

## Commands
- `uv run headrush status | pair | rig | tree [--paths] | get <path> | meta <path> | set <path> k=v | call <path> <method> [args] | watch | scan`
- `uv run headrush block [name] [--models] | recipe [name] | rate <1-5> [-n notes] [-t tag]... [-r recipe] | log [-n N] [-v]`
- `uv run ruff check src && uv run ruff format src` (strict rules: no blind `except` without `# noqa: BLE001`, use `datetime.UTC`)

## Code map
- `src/headrush/client.py`: `HeadRush` REST client, pairing, session cookie persisted in `~/.config/headrush/session.json`
- `src/headrush/catalogue.py`: `scan()` loads every rig in turn and writes `data/catalogue.json` and `data/rigs.md`
- `src/headrush/decode.py`: converts normalised 0..1 values to real units (ports the UI's `normalizeAlgo` curves)
- `src/headrush/rebuild.py`: `apply_entry()` rebuilds a catalogued rig onto the loaded buffer; `diff_loaded()` verifies it
- `src/headrush/knowledge.py`: block reference, recipes (with schema check of settings), rating log
- `knowledge/blocks.yaml`: hand-written reference for the 101 catalogued block types. `inspired_by` is copied verbatim from the
  official headrushfx.com Models tab and left blank when no source names it. Sweet spots marked `(general)` are unsourced judgement.
- `knowledge/recipes/*.yaml`: style recipes in real units (funk-clean, pop-chorus, electro-filter). Quote ratios like `"6:1"`: YAML 1.1 reads 6:1 as 361
- `data/log.jsonl`: rating log, one JSON line per `rate` (score, notes, tags, full snapshot of the loaded rig)
- `data/catalogue.json`: snapshot of all rigs (also the only backup of rigs since overwritten on the device)

## API facts
- REST base `/api/v1`: `GET subtree[/path]`, `GET|PUT object-properties/<path>`, `GET object-meta/<path>` (JSON schema),
  `POST object-method/<path>/<method>` with body `{"arguments": [...]}` and reply `{"methodReturnValue": ...}`.
- WebSocket `ws://<host>/`: `propertyValueChanged`, `objectAdded/Removed`, `objectPropertyAdded/Removed`, `webAccessChanged`.
  It goes idle after about 5 s without traffic; reconnect when that happens.
- Auth: `sessionID` cookie. Without it you get 401 `{"pairState":"notPaired"}`. `POST /api/auth` returns `pending` plus `pairPin`, which the user accepts on the device.
  Manage the cookie manually: httpx's cookie jar creates duplicate `sessionID` entries and raises `CookieConflict`.
- Block names: `/Evil/API/Blocks.ModuleTypes[id]`, where the chain has `/Evil/Engine/Patch/Chain.ModuleType1..14`.
  The object path is `/Evil/Engine/Patch/<name with spaces → _>`. A second instance of a block is a separate type, e.g. "Amp 2" → `Amp_2`.
  Block objects exist even when not in the chain, so writing to one that isn't in the chain has no audible effect.
- Changing a slot: `PUT Chain {"ModuleType<i>": id}`. `apply_entry` clears all slots first so a block never collides with itself while moving.
- Values are normalised 0..1; the real unit comes from `meta`: `minimum`/`maximum`, `x-options.format`, `x-options.normalizeAlgo`, `x-options.strings` (enums), `readOnly`.
- Rigs `/Evil/API/Rigs`:
  - `AllRig{Ids,Names,Colors}`, `loadedID`, `loadedName`, `dirty`;
  - `loadRigConfirm(rigId, srId)` (`srId` is `""` in All Rigs mode);
  - `saveRigAs(name, -1)`, `saveRig()`, `renameRig`, `deleteRig`.
- Setlists `/Evil/API/Setlists`:
  - `SetlistIds/Names/Counts`, `loadedID`;
  - `getSetlist(id)` returns JSON;
  - `loadSetlist("", true)` switches to **All Rigs** mode (it isn't a real setlist);
  - `saveSetlist(json.dumps({"id": uuid4, "name": "", "data": [{"id": rigId, "order": i}]}), newName)` (format when `hasSongView` is false).
- File listing: `FileAccess.ls(folder, fileType)`, e.g. `ls("Rigs", 4)`. Rig files couldn't be downloaded via `/files/`.
- Other objects: Tempo, AudioCtrl/Tuner, FFTCtrl (spectrum), Pedal1/2, FootSwitch, DrumsCtrl, GlobalEQ*, Settings/*, Tone3000, Cloud/Master.

## Safety rules (important)
- **The user plays and edits on the physical pedal while sessions run, and saves over rigs.** Always re-read state before writing;
  never assume the catalogue matches the device (09-GTR-Black Clean 64 was overwritten mid-session).
- Never overwrite an existing rig or setlist. Create with `saveRigAs`/new setlist ids only, after checking the name is free.
- Loading a rig changes the live sound and discards unsaved edits. Check `dirty` and ask before loading or scanning.
- Before any experiment, snapshot the current rig (`catalogue.read_loaded_rig`) so it can be restored.
- Destructive calls (`deleteRig`, `deleteSetlist`, `saveRig`) only on explicit request.

## Known gaps
- Footswitch and expression-pedal assignments are not captured by `scan` or `rebuild`.
- Synced delay times sometimes decode as negative ms (`Delay` when `Sync=on`); the `*_Synced` value is the one the pedal uses.
- Rig `Tempo` is still shown as a raw value.
- Changing a value via the API doesn't mark the rig `dirty`, but changing the chain does.
