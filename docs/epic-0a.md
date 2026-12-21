# Epic 0a: recording setup (Linux)

**Status: done 2026-12-21.** A live take and its reamp match in level, tone and time (lag 0.0 ms); both clean.
Findings and the manual pedal steps are in [setup-linux.md](setup-linux.md).

Part of the plan for guitar 1 (see [plan.md](plan.md)). Pedal setup and verified facts: [setup-linux.md](setup-linux.md).

## Goal
One command records 10 s live (dry and processed), and the same command can reamp that dry track.
The recording is Claude's ears for objective problems (gate chopping, mud, missing highs, clipping).

## Build (thin, in the Python library; CLI is a front-end)
- `record --seconds 10 --out take/`: writes `processed.wav` (ch 1/2) and `dry.wav` (ch 3/4), 48 kHz, 24-bit.
- `record --reamp take/dry.wav --out take2/`: the same command plays the dry track into the rig (Reamp mode) and records
  the processed result, aligned on the round-trip delay measured in that run (from the dry signal the pedal returns on
  in 3/4 in Reamp mode).
- `latency`: plays clicks through the pedal and shows the round-trip delay per click (diagnostic; saves it to config).
- Changed 2026-12-21: the delay varies by up to 2 ms between runs under PipeWire, so a delay saved once can't align
  within 1 ms; each reamp measures its own (setup-linux.md, "Round-trip delay").
- Libraries: `sounddevice` plus `soundfile`. Find the device by name (`Prime`), never by index.
- Open the device as S24_3LE at 48 kHz (32-bit is refused), or let PortAudio convert; check which works first.

## First steps
1. Confirm the channel map: tap the guitar and check that ch 3/4 is dry and ch 1/2 processed (the manual is v4.0.0, the pedal runs 5.1+).
2. Check the default output is not the pedal, so system sounds don't end up in a reamp (see setup-linux.md).
3. Find how Reamp mode is switched on (pedal menu or API) and note it in setup-linux.md.
4. Check on the pedal: the USB sample-rate setting, and whether USB Transfer and USB audio can be used together.
5. Compare a ch 1/2 recording with what the headphones play (Global EQ may apply to one only).

## Done when
- One record and one reamp of the same take, both WAVs clean (no clipping, no dropouts).
- The delay is measured and the reamped file lines up with the original within 1 ms (`record --reamp` prints the lag).
- `docs/setup-linux.md` lists the manual pedal steps (USB mode, sample rate, Reamp mode, USB Transfer answer).

## Out of scope
Analysis, NAM captures, the Bluetooth backing track.
