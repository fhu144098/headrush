# Linux setup: USB audio with the HeadRush Prime

Verified by hand on 2026-12-21 unless marked "to check".

## Pedal
- Turn on **USB audio** in the pedal's Global Settings first; the device doesn't appear without it.
- USB mode, on the pedal (not exposed by the API: the tree has no USB object; `Settings/Audio` only has
  `RigInput` = Guitar / FX Return L / Per Rig): **Live**, **DAW** or **Reamp**.
  - Live: for `record` (live takes). Verified 2026-12-21: in 1/2 is processed, in 3/4 is dry.
  - Reamp: for `record --reamp` and `latency`. Verified 2026-12-21: USB out 3/4 feeds the rig, and the pedal returns that
    signal on in 3/4 (7 samples ahead of the processed signal on in 1/2).
  - DAW: not used; what it does is to check.
- USB sample rate: set to 48 kHz on the pedal, and all takes so far are 48 kHz. The setting shows in red with "Offline";
  not investigated, since recording and reamp work at 48 kHz.
- USB Transfer (file mode) and USB audio at the same time: **no**. Checked 2026-12-21: turning on USB Transfer with USB
  audio on shows "content can not be exported/imported when using headrush as a usb audio interface".
  Not a problem in practice: the Remote Editor works over Wi-Fi. Turn USB audio off only to transfer files.
- Whether ch 1/2 matches the headphones (Global EQ?): to check. The Bluetooth backing track is probably not on USB: to check.

## Device
- ALSA: `hw:CARD=Prime`, USB ID `0763:401f`. Find it by name, not by card number (numbers change between boots).
- Capture: 4 channels, 48 kHz, **S24_3LE only** (32-bit formats are refused).
- Channel map (from the manual, to check on 5.1+): 1/2 processed, 3/4 dry guitar.
- Quick test: `arecord -D hw:CARD=Prime -c 4 -r 48000 -f S24_3LE -d 10 test.wav`
- PortAudio (`sounddevice`): raw `int24` isn't offered, but `int32`/`float32` work and PortAudio converts from S24_3LE.
  float32 holds 24-bit samples exactly; the tools write 24-bit WAVs.
- PipeWire keeps the pedal's playback device open, so ALSA `hw:` shows the pedal with 4 inputs and **0 outputs**.
  The tools use PipeWire's JACK interface instead (`pipewire-jack`, device "HeadRush Flex Prime Analog Surround 4.0"):
  8 inputs (captures 1–4, then the sink monitors 1–4) and 4 outputs, in one stream.
  The graph runs at 48 kHz only (`clock.allowed-rates [48000]`), so there is no resampling. The tools pin the buffer
  to 1024 frames (`PIPEWIRE_QUANTUM=1024/48000`).
- PortAudio's JACK backend flags the first callback as overflow/underflow when a stream starts; that is not a dropout.

## Round-trip delay (reamp alignment)
- PipeWire treats the pedal's capture and playback as two clocks and resamples between them. The delay then drifts
  *within* a run (measured: 4981 → 5646 → 5548 samples over 5 s). Fix, installed 2026-12-21: give both nodes the same
  `clock.name` (documented in `man pipewire-props`), in `~/.config/wireplumber/wireplumber.conf.d/51-headrush-prime-clock.conf`:
  ```
  monitor.alsa.rules = [
    {
      matches = [ { node.name = "~alsa_(input|output)\\.usb-HeadRush_HeadRush_Flex_Prime.*" } ]
      actions = { update-props = { clock.name = "api.alsa.headrush-prime" } }
    }
  ]
  ```
  then `systemctl --user restart wireplumber`. Check: `pw-dump | grep clock.name` shows `api.alsa.headrush-prime` on both.
  The Pro Audio card profile gives the same result (measured: spread 0) but renames the channels AUX0–3.
- With the rule, the delay is constant within a run (spread 0 over 10 clicks) but still changes **between** runs by
  up to about 2 ms (4925, 4935, 4843 samples), because PipeWire starts playback and capture independently.
  So `record --reamp` measures the delay on every run, from the in 3/4 return, and `latency` is only a diagnostic.
- Verified 2026-12-21: two reamps of the same track (delays 4924 and 4966) line up at 0.0 ms.

## Volume of the pedal output (important for reamp)
- The desktop volume of the pedal output is a **hardware** volume: the pedal applies it to every USB channel it receives.
  At 40 % (−23.88 dB) a reamp entered the rig 24 dB too low; with drive in the rig that also changes the tone
  (measured: 4–5 dB less at 4–8 kHz after level matching).
- `record --reamp` and `latency` set channels 3/4 of the pedal output to 0 dB for the run and restore them after;
  channels 1/2 (computer sound) keep your volume. `record --reamp` checks that the rig got the dry track at its
  recorded level (`return_gain_db` in `take.json`).
- Capture volume is at 0 dB (100 %): live takes are recorded at full level.
- Verified 2026-12-21: a live take and its reamp at unity match in level (−26.1 dB RMS both), tone (octave bands within
  0.1 dB) and time (lag 0.0 ms); the difference between the two is 53.7 dB below the signal.
- Listening back through the pedal at 40 % plays the takes 24 dB quieter than playing live, which makes them sound duller.
  Compare at matched loudness.

## Playback and the default output
- `aplay` played through the pedal, so PipeWire may have made it the default output.
  Check with `pactl get-default-sink` (and `wpctl status`) and set the default back to your usual output,
  so system sounds don't end up in a reamp. The tools should always open the pedal explicitly by name.
- Keeping the pedal as the default output is fine (computer sound in the pedal's headphones); keep other audio quiet
  during `record --reamp` and `latency`.
- 2026-12-21: the default sink *was* the pedal, and the sink monitor showed another app playing into it (about −45 dB RMS).
  `record` and `latency` now warn when anything other than their own playback reaches the pedal.

## Remote Editor and USB audio together
- Works. The Remote Editor talks to the pedal over the network (`headrushflexprime.local`), not USB.
- Tested: a 10 s `arecord` while changing a knob in the editor halfway through. The change was audible, with no clicks or dropouts.
