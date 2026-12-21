# Epic 0b: toolbox gaps

**Status: draft 2026-12-21**, waiting on the pedal checks below. Part of the plan for guitar 1 (see [plan.md](plan.md)).

## Goal
Close only the gaps that a named step of Epics 2–4 needs: pick a NAM capture by name and hear it in a rig, trust
`tweak`/`undo`/`restore` on the real pedal, and keep the results in one setlist per guitar with a tone card per tone.

## What we know already (from `data/catalogue.json`, no pedal needed)
- NAM is a block, `Neural Amp Modeler`. `LoadedClone` is a file path string (`fileType` 9, `startPath`
  `"Neural Amp Modeler"`), e.g. `Neural Amp Modeler/Tone 3000/AC30-6 TB Brl 3.nam` in the factory rigs #HR 03–10.
  It also has `Input`/`Output` (dB), `OutputMode` (Raw/Calibrated/Normalize), `Gate`, `EQ`, `LightMode` (Full/Lite).
- Other file pickers: IR `IR` (`fileType` 2, `"Impulse Responses"`), Amp Clone (7, `"Amp Clones"`), SuperClone (8, `"SuperClones"`), rigs (4).
- `encode` passes strings through, so `tweak "Neural Amp Modeler" LoadedClone=<path>` may already work. Not tried.
- TONE3000 tones are searched and downloaded on the pedal's touchscreen over Wi-Fi (firmware 5.1+), no computer needed.
  The API has a `Tone3000` object; its methods are not known yet.
- The pedal already has a setlist "Francois" (3 rigs) and the factory "01 GUITAR".

## Build, in this order (thin, in the library; CLI is a front-end)
1. **Prove NAM first** (needed by Epic 3, baselines: choose an amp capture per role).
   - By hand: download one TONE3000 capture on the touchscreen; find where the file lands with `FileAccess.ls`.
   - `files nam|ir [filter]`: list captures/IRs on the pedal (`FileAccess.ls`). Recipes may name a capture;
     the recipe check refuses a file that isn't on the pedal.
   - Load it into a session rig with `try`/`tweak`, read it back, and record a reamp take to hear it.
   - Look at the `Tone3000` object: if search/download works from the API, add `capture search|get`. If not, Claude
     proposes names and Francois downloads them on the touchscreen (by hand is fine).
2. **`tweak`/`undo`/`restore` on the pedal** (needed by Epics 3–4: tune a baseline, back out a change). Run each once on a
   snapshot of a scratch rig; fix what breaks; move them out of "Known gaps".
3. **Setlist per guitar** (needed by Epic 4: save the setlist). `setlist new <name>` (fresh id, name must be free) and
   `setlist add <rig>`, which only edits a setlist this tool created. Naming: see Questions.
4. **Tone card** (needed by Epic 4). `card` writes `knowledge/tones/<guitar>/<rig>.md`: in my words / chain (generated from
   the loaded rig) / why each choice. Plain Markdown, no template engine.
5. **Looper for the loop roles** (needed by Epic 4: Loop rhythm/lead): only if the looper needs per-rig setup that the
   API can do. Otherwise note the manual steps in a doc.

## Done when
- A capture chosen by name is loaded via the API into a session rig, read back, and heard in a reamp take.
- `tweak`, `undo` and `restore` each pass once on the pedal.
- A setlist for guitar 1 exists, holding one rig saved with `save-as`, with its tone card in the repo.

## Out of scope
Analysis and quality checks (Epic 3), footswitch/expression capture in `scan`/`rebuild`, MCP server, guitar 2,
bulk capture downloads.

## Questions (to answer before building)
See the project thread; answers go here.
