# Epic 0b: toolbox gaps

**Status: done 2026-12-21.** Pedal probes done (firmware 5.2). Part of the plan for guitar 1 (see [plan.md](plan.md)).

## Goal
Close only the gaps that a named step of Epics 2–4 needs: pick a NAM capture by name (TONE3000 or one already on the
pedal; built-in amp models are just as welcome) and hear it in a rig, trust
`tweak`/`undo`/`restore` on the real pedal, and keep the results in one setlist per guitar with a tone card per tone.

## What we know already
- NAM is a block, `Neural Amp Modeler`. `LoadedClone` is a file path string (`fileType` 9, `startPath`
  `"Neural Amp Modeler"`), e.g. `Neural Amp Modeler/Tone 3000/AC30-6 TB Brl 3.nam` in the factory rigs #HR 03–10.
  It also has `Input`/`Output` (dB), `OutputMode` (Raw/Calibrated/Normalize), `Gate`, `EQ`, `LightMode` (Full/Lite).
- Other file pickers: IR `IR` (`fileType` 2, `"Impulse Responses"`), Amp Clone (7, `"Amp Clones"`), SuperClone (8, `"SuperClones"`), rigs (4).
- `encode` passes strings through, so `tweak "Neural Amp Modeler" LoadedClone=<path>` may already work. Not tried.
- Probe 2026-12-21 (firmware 5.2, signed in to TONE3000):
  - Captures downloaded on the touchscreen land in `Neural Amp Modeler/Tone 3000/` (e.g. `Fortin_TS9_1.nam`), next to
    the factory ones; 8 files there. `ls("Neural Amp Modeler", 9)` and `ls("Impulse Responses", 2)` return `[]`:
    `ls` lists files only, not folders, and IRs (if any) sit in a subfolder or there are none.
  - `/Evil/API/Tone3000` has `isLoggedIn`, `searchInProgress`, and methods `searchTones(str)`, `fetchModels(str)`,
    `downloadModelToDevice(int, str, str)`, `downloadModelForDemo(int, str, str)`, `startDemo(str)`/`stopDemo()`, plus login
    methods. From the web UI bundle (each payload is a JSON string; replies are JSON with `success`/`errorMessage`):
    - `searchTones(json.dumps({"query", "page", "pageSize": 25, "filters", "sortMode", "feedMode"}))` returns
      `{"total", "tones": [...]}`. Values for `filters`/`sortMode`/`feedMode` unknown: try without them first.
    - `fetchModels(json.dumps({"toneId": id, "architecture": 1|2}))` returns a tone's models (1 = NAM A1, 2 = A2),
      each with `id`, `url`, `name`.
    - `downloadModelToDevice(model_id, url, file_name)` writes `Neural Amp Modeler/Tone 3000/<file_name>`. The UI first
      checks with `ls("Neural Amp Modeler/Tone 3000", 9)` that the name is free; so do we (never overwrite).
- Looper: global, long press on footswitch 2, nothing changes per rig. Nothing to build.
- The pedal already has a setlist "Francois" (3 rigs, left alone) and the factory "01 GUITAR".

## Build, in this order (thin, in the library; CLI is a front-end)
1. **Prove NAM first** (needed by Epic 3, baselines: choose an amp capture per role).
   - `files nam|ir [filter]`: list captures/IRs on the pedal (`FileAccess.ls`). Recipes may name a capture;
     the recipe check refuses a file that isn't on the pedal.
   - Load it into a session rig with `try`/`tweak`, read it back, and record a reamp take to hear it.
   - `capture search <words>` (tones, with their A1/A2 models) and `capture get <model id>` (refuses a name already on
     the pedal; download only adds a file). If search fails without the unknown fields, fall back: Claude proposes
     names and Francois downloads them on the touchscreen.
2. **`tweak`/`undo`/`restore` on the pedal** (needed by Epics 3–4: tune a baseline, back out a change). Run each once on a
   snapshot of a new scratch rig `ZZ Claude test` (made with `save-as`); fix what breaks; move them out of "Known gaps".
3. **Setlist per guitar** (needed by Epic 4: save the setlist). `setlist new <name>` (fresh id, name must be free) and
   `setlist add <rig>`, which only edits a setlist this tool created (agreed 2026-12-21) and saves the old JSON to
   `data/` first. Guitar 1 is the Jazzmaster: setlist `G1 Jazzmaster`, rigs `JM Loop Rhythm`, `JM Loop Lead`,
   `JM Backing`, `JM Scales`. The CLAUDE.md safety rule gets this one exception.
   (Roles were dropped on 2026-12-21: new rigs are named after their reference sound, `JM <display name>`. `JM Loop Rhythm` stays as made.)
4. **Tone card** (needed by Epic 4). `card` writes `knowledge/tones/<guitar>/<rig>.md`: in my words / chain (generated from
   the loaded rig) / why each choice. Plain Markdown, no template engine.

## Done when
- A capture chosen by name is loaded via the API into a session rig, read back, and heard in a reamp take.
- `tweak`, `undo` and `restore` each pass once on the pedal.
- A setlist for guitar 1 exists, holding one rig saved with `save-as`, with its tone card in the repo.

## Out of scope
Looper setup (global, by hand), analysis and quality checks (Epic 3), footswitch/expression capture in `scan`/`rebuild`, MCP server, guitar 2,
bulk capture downloads.

## Result (2026-12-21)
- `files nam|ir` walks subfolders (`ls(folder, 0)` lists folders). `capture search` works with only `query`/`page`/`pageSize`;
  the reply sits under `result`. `capture get 385845` put `Deluxe Reverb A2 sdatkinson.nam` on the pedal; the same name again is refused.
- `tweak "Neural Amp Modeler" "LoadedClone=Deluxe Reverb A2"` loaded it by bare name and read it back; recipe
  `jm-loop-rhythm-draft` names it, `try` loaded it, and `record --reamp takes/check/dry.wav --out takes/0b-jm-draft` is clean (peak -12 dBFS).
- `tweak`, `undo`, `restore` each passed on `ZZ Claude test`. Fixed on the way: `restore` now answers the save/discard dialog that
  `loadRigConfirm` opens on a dirty rig; the `"__potential_double__"` placeholder of an unused capture slot equals `""`.
- Setlist `G1 Jazzmaster` holds `JM Loop Rhythm` (saved with `save-as`); its card is `knowledge/tones/jazzmaster/JM Loop Rhythm.md`.
- Found: `saveRigAs` in setlist mode also appends the rig to the loaded setlist. `ZZ Claude test` is in "Francois" because of it
  (left for Francois to remove). The pedal is now in All Rigs mode.
