# Linux setup: USB audio with the HeadRush Prime

Verified by hand on 2026-12-21 unless marked "to check".

## Pedal
- Turn on **USB audio** in the pedal's Global Settings first; the device doesn't appear without it.
- Reamp mode: to check (where it is, and whether the API can switch it).
- USB sample rate on the pedal: to check that it is set to 48 kHz.
- USB Transfer (file mode) and USB audio at the same time: to check.
- Whether ch 1/2 matches the headphones (Global EQ?): to check. The Bluetooth backing track is probably not on USB: to check.

## Device
- ALSA: `hw:CARD=Prime`, USB ID `0763:401f`. Find it by name, not by card number (numbers change between boots).
- Capture: 4 channels, 48 kHz, **S24_3LE only** (32-bit formats are refused).
- Channel map (from the manual, to check on 5.1+): 1/2 processed, 3/4 dry guitar.
- Quick test: `arecord -D hw:CARD=Prime -c 4 -r 48000 -f S24_3LE -d 10 test.wav`

## Playback and the default output
- `aplay` played through the pedal, so PipeWire may have made it the default output.
  Check with `pactl get-default-sink` (and `wpctl status`) and set the default back to your usual output,
  so system sounds don't end up in a reamp. The tools should always open the pedal explicitly by name.

## Remote Editor and USB audio together
- Works. The Remote Editor talks to the pedal over the network (`headrushflexprime.local`), not USB.
- Tested: a 10 s `arecord` while changing a knob in the editor halfway through. The change was audible, with no clicks or dropouts.
