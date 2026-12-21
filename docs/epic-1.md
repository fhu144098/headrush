# Epic 1: references (guitar 1, Jazzmaster)

Goal: a collection of guitar-only sounds I like, one tone to build per sound in Epic 3. No roles (dropped 2026-12-21).

## Done when
- The sounds are in `references/jazzmaster/` and `uv run headrush refs jazzmaster` lists them. **Done 2026-12-21** (5 WAVs from samplefocus.com).
- Optional: a few words per sound on what I like, in `references/jazzmaster/notes.yaml` (or said in a thread).

## What the files say (Claude's read, 2026-12-21)
All are 44.1 kHz stereo WAVs, studio-mixed loops. Bands are each band's share of the total energy.

| Sound | bpm, key | Length | Brightness (centroid) | Above 5 kHz | Stereo | Notes |
|---|---|---|---|---|---|---|
| Clean electric guitar | 116, B major | 8.3 s | 550 Hz | -53 dB | near mono | even dynamics (5 dB swing): compressed |
| Funky tropical guitar riff | 125, C major | 7.7 s | 1.6 kHz | -46 dB | L and R unrelated | the only mid-forward one; little low end; two takes panned or a wide stereo effect |
| Jazz guitar chord melody sentimental mood | 62, D minor | 32 s | 260 Hz | -57 dB | near mono | dark, full lows: neck pickup, tone rolled off |
| Lofi guitar beach time wurly | 90, A minor | 12 s | 390 Hz | -44 dB | L and R unrelated | quiet (-26 dB RMS), widest dynamics; lo-fi, likely a wobble effect |
| Romantic guitar chords | 75, G minor | 38 s | 200 Hz | -50 dB | mono | darkest; clean ending, no tail |

What this means for Epic 3:
- **None of them is bright.** Almost nothing above 5 kHz in any of them. Iteration 1's "no highs" problem may have been
  mud (too much 200–500 Hz) rather than too little treble: the quality check should compare against these, not against a "bright" ideal.
- Two of the five are wide stereo (Funky, Lofi). The pedal can do that with a stereo chorus/delay after a mono amp.
- Long names: `JM Jazz guitar chord melody sentimental mood` is 44 characters; shorten at `save-as` if the pedal refuses it.
