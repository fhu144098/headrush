# Epic 0a: recording setup (Linux)

Part of the plan for guitar 1 (see [plan.md](plan.md)). Pedal setup and verified facts: [setup-linux.md](setup-linux.md).

## Goal
One command records 10 s live (dry and processed), and the same command can reamp that dry track.
The recording is Claude's ears for objective problems (gate chopping, mud, missing highs, clipping).

## Build (thin, in the Python library; CLI is a front-end)
- `record --seconds 10 --out take/`: writes `processed.wav` (ch 1/2) and `dry.wav` (ch 3/4), 48 kHz, 24-bit.
- `reamp take/dry.wav --out take2/`: plays the dry track into the rig (Reamp mode) and records the processed result,
  aligned using the measured round-trip delay.
- `latency`: plays a click through the pedal, measures the round-trip delay and saves it to config.
- Libraries: `sounddevice` plus `soundfile`. Find the device by name (`Prime`), never by index.
- Open the device as S24_3LE at 48 kHz (32-bit is refused), or let PortAudio convert; check which works first.

## First steps
1. Confirm the channel map: tap the guitar and check that ch 3/4 is dry and ch 1/2 processed (the manual is v4.0.0, the pedal runs 5.1+).
2. Check the default output is not the pedal, so system sounds don't end up in a reamp (see setup-linux.md).
3. Find how Reamp mode is switched on (pedal menu or API) and note it in setup-linux.md.

## Done when
- One record and one reamp of the same take, both WAVs clean (no clipping, no dropouts).
- The delay is measured and the reamped file lines up with the original within 1 ms.
- `docs/setup-linux.md` lists the pedal settings, including how to enter Reamp mode.

## Out of scope
Analysis, NAM captures, the Bluetooth backing track.
