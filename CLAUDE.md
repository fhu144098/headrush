# headrush — building tones per guitar on a HeadRush Prime pedal

Python (uv) client for the HeadRush Prime "Remote Editor" API at `http://headrushflexprime.local./`.
The API is undocumented; everything here was reverse-engineered from the web UI bundle
(`/static/js/main.*.js`). Goal, epics and decisions: [docs/plan.md](docs/plan.md)
(build a tool only when a named step in a later epic needs it). Epic 0a (recording setup) is done: [docs/epic-0a.md](docs/epic-0a.md), USB audio setup: [docs/setup-linux.md](docs/setup-linux.md).
Epic 0b (toolbox gaps) is done: [docs/epic-0b.md](docs/epic-0b.md). Epic 1 (references): [docs/epic-1.md](docs/epic-1.md). Next: Epic 2 (guitar profile): [docs/epic-2.md](docs/epic-2.md).

## Commands
- `uv run headrush status | pair | rig | tree [--paths] | get <path> | meta <path> | set <path> k=v | call <path> <method> [args] | watch | scan`
- `uv run headrush block [name] [--models] | recipe [name] | rate <1-5> [-n notes] [-t tag]... [-r recipe] | log [-n N] [-v]`
- Session (writes to the pedal; each one asks `[y/N]` on a TTY, refuses without `--yes` when not on a TTY):
  `snapshot | session [--end] | try <recipe> [--dry-run] | tweak <block> Param=value... | undo [--force] | restore [--reload|--rebuild] [--force] | save-as <new name>`.
  `try --dry-run` only reads. Claude: always run it first, show the plan, and get the user's OK before `--yes`.
- Files and captures: `files nam|ir [filter]` (read only) | `capture search <words> [--page N] [-n N]` (read only) |
  `capture get <model id> [--name NAME]` (adds a file to the pedal, asks `[y/N]`; refuses a name already there).
  `tweak`/recipes accept a capture or IR by bare name (`LoadedClone=Fortin_TS9_1`); a file not on the pedal is refused.
- Setlists and cards: `setlist` (list, `ours` = made here) | `setlist new <name>` | `setlist add <rig> [--to <setlist>]` (only
  setlists this tool created) | `card <guitar> [-w words]` (writes `knowledge/tones/<guitar>/<rig>.md` for the loaded rig)
- References (Epic 1): `refs [guitar]` lists `references/<guitar>/*.wav` with display names from the file name
  (`clean-electric-guitar_116bpm_B_major.wav` -> "Clean electric guitar", 116 bpm, B major); what I like goes in `references/<guitar>/notes.yaml`
- Audio (pedal USB mode Live for `record`, Reamp for the last two; playback asks `[y/N]`):
  `record --seconds 10 --out <take>/ | record --reamp <take>/dry.wav --out <take2>/ | latency`
- `uv run ruff check src && uv run ruff format src` (strict rules: no blind `except` without `# noqa: BLE001`, use `datetime.UTC`)

## Code map
- `src/headrush/client.py`: `HeadRush` REST client, pairing, session cookie persisted in `~/.config/headrush/session.json`
- `src/headrush/catalogue.py`: `scan()` loads every rig in turn and writes `data/catalogue.json` and `data/rigs.md`
- `src/headrush/decode.py`: converts normalised 0..1 values to real units (ports the UI's `normalizeAlgo` curves)
- `src/headrush/encode.py`: real units to normalised values (inverse curves, units like `4.8k`/`350ms`/`6:1`, enums by name).
  `encode_settings()` handles synced params: `Delay=1/8` sets `Sync` on plus `Delay_Synced`; `Delay=350 ms` turns sync off
- `src/headrush/rebuild.py`: `apply_entry()` rebuilds a catalogued rig onto the loaded buffer (enum/model params are written first,
  in their own PUT); `diff_states()`/`block_changes()` compare two `read_loaded_rig()` states
- `src/headrush/session.py`: `Session` stored in `data/session.json` (snapshot plus full before/after state per step, archived to
  `data/sessions/` on `--end`). Refuses to write if another rig is loaded. `undo`/`restore` refuse if the pedal changed since the last step.
  `try` replaces the chain with the recipe's blocks (serial), resets each block to its schema defaults, then applies the settings and reads them back.
  `restore` reloads the rig when the snapshot was clean (this also restores footswitch assignments) and rebuilds it otherwise.
  Verified on the pedal: `try` (2026-11-27), `tweak`, `undo`, `restore` (2026-12-21)
- `src/headrush/knowledge.py`: block reference, recipes (with schema check of settings, and of named files when the pedal answers), rating log
- `src/headrush/files.py`: files on the pedal (recursive `ls`), `PedalFiles.resolve_settings()` (bare name -> full path, used by
  `tweak`/`try`), TONE3000 `search()`/`get()`. Models seen by search are cached in `data/captures.json` (`get` needs their URL)
- `src/headrush/setlists.py`: `new()`/`add()`; registry of our setlists in `data/setlists.json`, backups before each edit in `data/setlists/`
- `src/headrush/references.py`: reference sounds per guitar, `parse_name()` (samplefocus file names), `listing()`
- `src/headrush/cards.py`: tone cards. Re-running regenerates only the Chain section
- `src/headrush/audio.py`: USB audio (Epic 0a). Finds the device by name via PipeWire's JACK interface; `record()` writes
  `processed.wav` (in 1/2), `dry.wav` (in 3/4) and `take.json` (levels, clipping, dropouts); `reamp()` plays a dry track on
  USB out 3/4, finds it in the in 3/4 return to get this run's delay, and trims by it; `measure_latency()` is a diagnostic.
  Needs the WirePlumber `clock.name` rule (docs/setup-linux.md), or the delay drifts within a take. `unity_reamp_volume()`
  holds USB out 3/4 at 0 dB during a run (the desktop volume of the pedal output is a hardware volume)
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
    To edit one in place: same `id` and `name`, `newName` `""`. Returns the setlist id.
- File listing: `FileAccess.ls(folder, fileType)`, e.g. `ls("Rigs", 4)`; files only, no recursion. `fileType` 0 lists the subfolders.
  NAM 9 (`Neural Amp Modeler/Tone 3000/`), IR 2 (`Impulse Responses/{Choptones,HeadRush,Matched Cabs,User}/`). Rig files couldn't be downloaded via `/files/`.
- File params (`x-options.fileType`/`startPath`, e.g. NAM `LoadedClone`, IR `IR`) hold the path from the root: `Neural Amp Modeler/Tone 3000/x.nam`.
- TONE3000 `/Evil/API/Tone3000` (`isLoggedIn`): methods take a JSON string and answer `{"success", "result" | "errorMessage"}`.
  `searchTones({"query","page","pageSize"})` -> `result.{total,total_pages,tones}`; `fetchModels({"toneId","architecture":1|2})` -> `[{id,name,url}]`;
  `downloadModelToDevice(id, url, name)` writes `Neural Amp Modeler/Tone 3000/<name>.nam` (name without extension, UI replaces `<>:"/\|?*` by X).
- Other objects: Tempo, AudioCtrl/Tuner, FFTCtrl (spectrum), Pedal1/2, FootSwitch, DrumsCtrl, GlobalEQ*, Settings/*, Tone3000, Cloud/Master.

## Safety rules (important)
- **The user plays and edits on the physical pedal while sessions run, and saves over rigs.** Always re-read state before writing;
  never assume the catalogue matches the device (09-GTR-Black Clean 64 was overwritten mid-session).
- Never overwrite an existing rig or setlist. Create with `saveRigAs`/new setlist ids only, after checking the name is free.
  One exception (agreed 2026-12-21): `setlist add` edits setlists this tool created (`data/setlists.json`), after saving the old JSON.
- Loading a rig changes the live sound and discards unsaved edits. Check `dirty` and ask before loading or scanning.
- Before any experiment, snapshot the current rig (`catalogue.read_loaded_rig`) so it can be restored.
- Destructive calls (`deleteRig`, `deleteSetlist`, `saveRig`) only on explicit request.

## Known gaps
- Footswitch and expression-pedal assignments are not captured by `scan` or `rebuild`.
- When a param is tempo-synced, the device stores `-1.0` in the free param (`Delay`, `Rate`...). Decoding shows the `*_Synced` note
  value instead. The ms/Hz figure next to it uses the rig `Tempo` (linear 30..240 BPM), which may not be the tempo in use when
  `TempoFromMaster` is on (read here as "global"; that mapping is a guess).
- `saveRigAs` while a setlist is loaded also appends the new rig to that setlist (`save-as` warns about it). `ZZ Claude test`
  landed in "Francois" this way on 2026-12-21.
- Reloading a saved rig can change values of blocks that are off: `Chorus.Rate` came back 1.2 Hz where the snapshot read 0.5 Hz
  (`ZZ Claude test`, 2026-12-21). Unexplained; a value settling after load is one guess.
- Changing a value via the API doesn't mark the rig `dirty`, but changing the chain or a file param (`LoadedClone`) does.
- `loadRigConfirm` on a dirty rig opens the save/discard dialog on the touchscreen (`/Evil/API/RigSaveDialog`, `displayDialog`;
  methods `save`, `saveRigAs(name)`, `discard`, `cancel`). `restore` answers it with `discard`.
