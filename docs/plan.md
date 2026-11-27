# Plan: a sound-exploration tool for the HeadRush Prime

## Goal
Make it fast to **try, compare and remember** tones on the pedal, driven in conversation
("make it funkier", "less fizz") while the user plays. Picking rigs from block names alone
doesn't work: the first attempt ("Funk Clean 64") sounded bad. The tool needs knowledge of what
each block does, and feedback from the user's ears.

## What exists
- Device client and CLI with pairing, read/write, method calls and a WebSocket watch (see CLAUDE.md).
- `scan` builds a catalogue of all rigs, with chains, blocks, parameters and schemas for the 101 block types used.
- Decoder to real units; rebuilding a rig from the catalogue, with verification.

## Step 1: Knowledge base and rating log (done 2026-11-27 for the 101 catalogued blocks; 163 left)
- `knowledge/blocks.yaml`: one entry per block type, starting with the 101 used in the catalogue, then all 264.
  For each: category/role, the real-world gear it's modelled on (only when a source says so),
  the 2–4 parameters that matter, sensible ranges, common pitfalls and a source.
  Sources: the HeadRush Prime manual and model list first, then reputable web tone guides. Cite them, and don't invent model origins.
- `knowledge/recipes/*.yaml`: style recipes (start with funk clean, pop clean/chorus, electro/synth),
  each with a chain template, key settings in real units, why it works, and variations.
- `data/log.jsonl` with a CLI to rate a tried tone: full settings snapshot, score 1–5, free-text notes, tags.
- Lookup helpers: `headrush block <name>` shows the reference and schema; `headrush recipe <name>` shows a recipe.

## Step 2: Safe editing in real units (in progress, started 2026-11-27)
- [x] Encoder (the inverse of `decode`): `tweak <block> Drive="60 %"`, enums by name, synced values like `1/8`.
- [x] `Session`: snapshot, `try <recipe>` with read-back check, `tweak`, undo/restore, `save-as` (new free name only).
  First real run 2026-11-27: `try funk-clean` on Funk Clean 64 read back exactly, with no other differences from the target.
- [x] Fix the negative synced-delay decoding and the tempo display.
- [x] First real `try` on the pedal: the Amp `Type` change didn't override the knobs written after it. `undo`/`restore` not yet run on the pedal.
- [ ] Trial log: funk-clean disliked on 2026-11-27, with no details yet. Get specifics and tweak by ear, one block at a time.
- [ ] Read and write footswitch / expression-pedal assignments (`FootSwitch`, `Pedal1/2`), and include them in scan and rebuild.
- [ ] WebSocket reconnect.

## Step 3: MCP server
- Expose the tools to Claude: state, catalogue search, block/recipe lookup, `try_recipe`, `tweak`, A/B, snapshot/restore, `rate`, `save_as`.
- The loop: the user plays and reacts, Claude adjusts and logs, and good results become recipes.

## Step 4 (optional): Measurement
- Stream `FFTCtrl` spectrum over the WebSocket to get brightness, low-end and filter sweep without extra hardware.
- Check whether the Prime's USB audio supports recording and re-amping a DI clip on the Mac, for fair A/B comparisons.

## Risks
- An undocumented API that firmware updates may change: keep the device layer thin.
- Overwriting rigs: snapshots, the catalogue as backup, "save as" only.
- Taste isn't measurable: the rating log is the ground truth.
