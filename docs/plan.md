# Plan: tones I love, per guitar

## Why
For each of my guitars, build a set of tones I love for how I practice, by pairing my ears with Claude's
knowledge, with the recording catching technical problems, and learning signal chains along the way.

Iteration 1 ("funk clean", Nov 2026) failed twice: technically (gate cut too much, muddy, no highs) because
Claude edited blind, and on taste because the target was a guess.

## Three pillars
1. **My sets**: one setlist per guitar on the pedal.
2. **My taste**: found through references plus a questionnaire in natural words (A/B, feel tests: soft/hard, volume roll-back).
3. **My learning**: a tone card per saved tone: in my words / what's in the chain / why each choice.

Per guitar: a collection of reference sounds I like, and one tone per reference. No practice roles (dropped 2026-12-21:
I'd rather collect sounds I like than fill fixed slots). I practice on headphones, looping or over backing tracks.

Who does what: me = ears and taste; Claude = knowledge and hands; the USB recording = Claude's ears for objective problems.

## What exists
REST/WebSocket client and CLI, rig catalogue, decoder/encoder in real units, rebuild, sessions
(`try`/`tweak`/`undo`/`restore`/`save-as`), block reference (101 blocks), recipes, rating log, USB audio
(`record`, `record --reamp`, `latency`). See CLAUDE.md.

## Epics for guitar 1
- **0a. Recording setup (Linux)**, **done 2026-12-21**: 4-in/4-out USB audio at 48 kHz, record live ch 1–4, reamp a WAV, measure round-trip delay,
  list manual pedal steps. Done when one command records 10 s (dry + processed) and the same command can reamp that dry track.
  Spec: [epic-0a.md](epic-0a.md).
- **0b. Toolbox gaps**, **done 2026-12-21**: only tools a later step needs. Prove first: load a NAM capture (`LoadedClone`) and get Tone3000 captures
  onto the pedal. Then: test undo/restore on the pedal, list captures/IRs (`FileAccess.ls`), setlist per guitar,
  footswitch/looper assignments, tone card file. Spec: [epic-0b.md](epic-0b.md).
- **1. References**, **done 2026-12-21** ([epic-1.md](epic-1.md)): guitar-only sounds I like, per guitar, in `references/<guitar>/` (WAVs from samplefocus.com; the display
  name comes from the file name, see `refs`), plus optionally what I like in each (`notes.yaml`). They are mixed: a direction, not an exact target.
- **2. Guitar profile**: dry recordings (silence, standard riff, soft/hard) → gate, input gain, pickup character.
  Spec: [epic-2.md](epic-2.md).
- **3. Baselines**: one tone per reference, rig named after it (`JM <display name>`, in setlist `G1 Jazzmaster`). A quality check
  (gate chopping, mud, missing highs, level matching) compares each with its reference before I hear it.
- **4. Practice tests**: use each tone in real practice, tweak via the questionnaire, write tone cards, save the setlist.
- **5. Retrospective**: what worked / what hurt / what to automate → update this plan before guitar 2.

**Order**: 0a and 1 in parallel → 0b → 2 → 3 → 4 → 5.

## Decisions
- One guitar first, to find the workflow.
- By hand and in conversation first. A tool is built only if a named step in a later epic uses it; everything else goes to "Later".
- One epic at a time, short DoDs, no long documents.
- Baselines start from built-in amp models, which can be tuned (gain, EQ, bright, presence, master, separate cab and mic).
  A NAM capture is one amp at one setting, with only input/output, a 3-band EQ and a gate: use one only when it sounds clearly
  better than any built-in, and shape it with an EQ block after it (decided 2026-12-21, after hearing the Deluxe Reverb capture).
- Claude Code on the computer next to the pedal. Logic lives in the Python library; CLI and a possible MCP server are thin
  front-ends, decided at the retrospective.

## Risks
- Taste is the hardest part; the recording only catches technical problems. References (Epic 1) are the answer.
- A/B favours the louder tone: always level-match before comparing.
- Tooling can eat the project: time-box epics, keep first versions thin.
- Reverse-engineered API; firmware may break it. The manual is v4.0.0, the pedal runs 5.1+: check USB facts on the pedal.
- Reamp enters after the guitar input: no pickup interaction, noise floor or volume roll-back. Gate checks need live dry recordings with real silence.
- USB 1/2 may differ from the headphones: Global EQ is flat, so probably not; takes played back through the pedal at the
  desktop volume (40 %) sound dull because they're 24 dB quieter. The Bluetooth backing track probably isn't recorded.

## Later (not planned until an epic needs it)
- MCP server (decide at the retrospective).
- Block reference for the remaining 163 block types; more style recipes.
- WebSocket reconnect; `FFTCtrl` spectrum streaming.
- Capture footswitch/expression assignments in `scan` and `rebuild` (beyond what 0b needs for the looper).
