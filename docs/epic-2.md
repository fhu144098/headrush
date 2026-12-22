# Epic 2: guitar profile (guitar 1, Jazzmaster)

**Status: spec, not started.** Part of the plan for guitar 1 (see [plan.md](plan.md)).

## Goal
Know the Jazzmaster's dry signal before building tones on it, so every Epic 3 baseline starts with the right
input gain and a gate that doesn't chop (iteration 1's first technical failure). Also note what each pickup sounds
like, to pick the pickup per reference in Epic 3.

## What we know already
- `record` (USB mode **Live**) writes `dry.wav` from in 3/4: the guitar input with no effects (manual, verified 2026-12-21).
  Reamp can't be used here: it enters after the guitar input, so it has no real noise floor and no pickup interaction.
- The rig's **In** settings (manual 4.4.2, "In"): Input Gain -60..+12 dB, Gate Thrsh -120..0 dB, Gate (release)
  1..3000 ms, Noise Filt -120..-60 dB. They can be **locked** as global input settings, or follow each rig.
  Not found in the API yet: the catalogue has a `Gate` block (Threshold, Release, FilterThreshhold) but no input gain.
- The guitar: Harley Benton Jazzmaster DIY kit, probably P90s (hotter and more mids than Fender Jazzmaster pickups,
  and they hum like single coils). I mostly play the neck pickup, volume full, tone about 3/10.
- I practice in the living room; the nearest screen is a TV 2 m away.
- The Jazzmaster references (Epic 1) are all dark and clean: nothing in this epic needs drive levels.

## Recordings (live, dry, 48 kHz, in the spot where I practice)
Takes go in `takes/jazzmaster/profile/<name>/` (git-ignored). My usual knobs unless noted: volume 10, tone 3.
Pickups: neck, both, bridge. Every pickup gets a silence and a riff take; the knob variations are on the neck
only, since it's the one I play (all combinations would be 12 takes for little gain).

| Take | Pickups | What I do | What it gives |
|---|---|---|---|
| `silence` | all 3 | 10 s plugged in, volume up, hands off the strings | noise floor, hum (50 Hz and harmonics) vs hiss |
| `riff` | all 3 | the standard riff, normal strength | level, pickup character |
| `soft`, `hard` | neck | the standard riff, very soft then very hard | dynamic range, peak for input gain |
| `tone10` | neck | the standard riff with tone full up | what the tone knob takes away at 3 (it's a treble cut) |
| `rollback` | neck | the standard riff with volume at about 6 | how the level and highs drop (Epic 4 feel test) |

**Standard riff** (about 20 s, the same on every future guitar), a ii-V-I-vi in C:
1. Dm7, G7, Cmaj7, Am7, one bar each, strummed;
2. a single-note line: two bars of notes played one at a time (no chords), e.g. a C major scale or the Cmaj7 arpeggio
   (C E G B) climbing up the neck. It shows how each pickup handles picked notes and the higher strings;
3. a last Cmaj7 left to ring until it's silent. The ring-out is what tests the gate.

## Build (thin, in the library; the CLI is a front-end)
- `analyze <wav>...` prints, per file: peak and RMS, noise floor (quietest 10 % of 50 ms windows), hum share (50 Hz
  and harmonics vs the rest of the noise), octave bands and spectral centroid, and the ring-out decay (time from the
  last chord to the noise floor). Epic 3's quality check reuses it (mud, missing highs, level matching, gate chopping).
- No profile tool: Claude writes the profile by hand from `analyze` output, in conversation.

## Steps
1. Find the In settings in the API (`tree --paths`, look for input gain and gate) and whether they're locked. Note it in CLAUDE.md.
2. Check that the In block's Input Gain doesn't change `dry.wav` (record the same strum at two gains).
3. Record the takes above, run `analyze`, write `knowledge/guitars/jazzmaster.yaml`:
   - `input_gain_db`: hard playing peaks around -6 dBFS after the gain, never clipping;
   - `gate`: threshold above the noisiest pickup's floor by a margin, below the ring-out until it's near silent; release long
     enough not to chop the ring-out; noise filter;
   - `pickups`: per position, a few words plus centroid, bands and noise floor.
4. Check the gate live: a session rig (`try`) with those In settings, record the riff on the noisiest pickup, and check the
   processed take: silence is silent, the ring-out fades instead of cutting, no clipping. Then I listen to it.

## Done when
- The takes are recorded and `analyze` runs on them.
- `knowledge/guitars/jazzmaster.yaml` holds input gain, gate settings and per-pickup character, each with the numbers behind it.
- One live take through the profile's In settings passes the check in step 4 and sounds fine to me.

## Out of scope
Building tones (Epic 3), amp or capture choice, full tone/volume sweeps on every pickup, other guitars.
