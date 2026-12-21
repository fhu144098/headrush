"""USB audio with the HeadRush Prime: record live takes, reamp a dry track, measure the round-trip delay.

Epic 0a (docs/epic-0a.md). Facts (docs/setup-linux.md):
  - USB capture: 4 channels at 48 kHz, S24_3LE on the wire. PortAudio converts to float32, which holds 24-bit
    samples exactly; WAVs are written back as 24-bit PCM.
  - Channel map (manual v4.0.0, to check on 5.1+): in 1/2 processed, in 3/4 dry guitar.
  - PipeWire holds the pedal's playback device, so full duplex goes through PipeWire's JACK interface: one stream
    for output and input gives a fixed round-trip delay. That device lists the 4 captures first, then the 4 monitors
    of the pedal sink (what the computer plays into it), which we use to spot other apps playing into a reamp.
  - The device is always found by name (`Prime`), never by index.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000
DEVICE_NAME = "Prime"
QUANTUM = (
    1024  # PipeWire buffer size, pinned so the measured delay stays valid between runs
)
CONFIG_FILE = Path.home() / ".config" / "headrush" / "audio.json"
PROCESSED = [0, 1]  # input channels 1/2
DRY = [2, 3]  # input channels 3/4
REAMP_OUT = [
    3,
    4,
]  # USB outputs that feed the rig in Reamp mode (to check on the pedal)
CLIP = 1.0 - 2.0**-22  # a 24-bit sample within 1 LSB of full scale
SILENT_DB = -80.0


class AudioError(Exception):
    pass


def _sd():
    """Import sounddevice lazily: PipeWire reads PIPEWIRE_QUANTUM when PortAudio initialises (at import)."""
    os.environ.setdefault("PIPEWIRE_QUANTUM", f"{QUANTUM}/{SR}")
    import sounddevice

    return sounddevice


@dataclass
class Device:
    index: int
    name: str
    hostapi: str
    inputs: int
    outputs: int

    @property
    def has_monitor(self) -> bool:
        return self.hostapi.startswith("JACK") and self.inputs >= 8


def find_device(duplex: bool = False) -> Device:
    """The pedal by name. Prefers PipeWire's JACK device (it can play and record in one stream)."""
    sd = _sd()
    found = []
    for i, d in enumerate(sd.query_devices()):
        if DEVICE_NAME.lower() not in d["name"].lower():
            continue
        api = sd.query_hostapis(d["hostapi"])["name"]
        dev = Device(
            i, d["name"], api, d["max_input_channels"], d["max_output_channels"]
        )
        if dev.inputs >= 4 and (dev.outputs >= 4 or not duplex):
            found.append(dev)
    if not found:
        need = "4 inputs and 4 outputs" if duplex else "4 inputs"
        raise AudioError(
            f"No {DEVICE_NAME!r} audio device with {need}. Is USB audio on in the pedal's"
            " Global Settings, and PipeWire running?"
        )
    found.sort(key=lambda d: (not d.hostapi.startswith("JACK"), d.outputs < 4))
    return found[0]


# --- levels and checks -------------------------------------------------------------------------


def db(x: np.ndarray) -> float:
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return float(20 * np.log10(peak)) if peak > 0 else -240.0


def rms_db(x: np.ndarray) -> float:
    r = float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if x.size else 0.0
    return float(20 * np.log10(r)) if r > 0 else -240.0


def levels(x: np.ndarray) -> dict:
    """Peak, RMS and clipped-sample count per channel of a (frames, channels) array."""
    return {
        "peak_db": [round(db(c), 1) for c in x.T],
        "rms_db": [round(rms_db(c), 1) for c in x.T],
        "clipped": [int(np.sum(np.abs(c) >= CLIP)) for c in x.T],
    }


def _problems(x: np.ndarray, label: str) -> list[str]:
    lv = levels(x)
    out = []
    for ch, (n, p) in enumerate(zip(lv["clipped"], lv["peak_db"], strict=True), 1):
        if n:
            out.append(f"{label} ch{ch}: {n} clipped samples (peak {p} dBFS)")
    return out


# --- streams -----------------------------------------------------------------------------------


def _capture(dev: Device, frames: int, play: np.ndarray | None = None):
    """Record `frames` frames of every input; with `play` (frames, 2), also play it on REAMP_OUT in the same stream.

    Returns (capture with 4 or 8 channels, xrun flags). PortAudio's JACK backend flags the first callback as an
    overflow/underflow when the stream starts, so that one is not counted.
    """
    import threading

    sd = _sd()
    chans = 8 if dev.has_monitor else 4
    rec = np.zeros((frames, chans), dtype="float32")
    out_cols = [c - 1 for c in REAMP_OUT]
    state = {"pos": 0, "calls": 0}
    flags: set[str] = set()
    done = threading.Event()

    def callback(indata, *args):
        outdata = args[0] if play is not None else None
        n, status = args[-3], args[-1]
        if state["calls"] and status:
            flags.update(f.strip() for f in str(status).split(","))
        state["calls"] += 1
        pos = state["pos"]
        k = max(0, min(n, frames - pos))
        rec[pos : pos + k] = indata[:k, :chans]
        if outdata is not None:
            outdata.fill(0)
            outdata[:k, out_cols] = play[pos : pos + k]
        state["pos"] = pos + k
        if state["pos"] >= frames:
            raise sd.CallbackStop

    common = {
        "samplerate": SR,
        "dtype": "float32",
        "callback": callback,
        "finished_callback": done.set,
    }
    if play is None:
        stream = sd.InputStream(device=dev.index, channels=chans, **common)
    else:
        stream = sd.Stream(device=dev.index, channels=(chans, 4), **common)
    with stream:
        if not done.wait(frames / SR + 5):
            raise AudioError("The audio stream stalled.")
    return rec, sorted(flags)


def _monitor_leak(rec: np.ndarray, dev: Device) -> str | None:
    """Monitors of the outputs we keep silent: any signal there comes from another app."""
    if not dev.has_monitor:
        return None
    others = [4 + i for i in range(4) if i + 1 not in REAMP_OUT]
    level = rms_db(rec[:, others])
    if level > SILENT_DB:
        return (
            f"Another app is playing into the pedal ({level:.0f} dB RMS on unused USB outputs)."
            " It would end up in a reamp: set the default output elsewhere (docs/setup-linux.md)."
        )
    return None


UNITY = 65536  # PipeWire/pactl raw volume for 0 dB


def _pedal_sink() -> dict | None:
    try:
        out = subprocess.run(
            ["pactl", "-f", "json", "list", "sinks"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    for sink in json.loads(out):
        name = sink["name"]
        if name.startswith("alsa_output.usb-") and DEVICE_NAME.lower() in name.lower():
            return sink
    return None


def _set_sink_volume(name: str, values: list[int]) -> None:
    subprocess.run(["pactl", "set-sink-volume", name, *map(str, values)], check=True)


@contextmanager
def unity_reamp_volume(notes: list[str]):
    """Hold the pedal output's reamp channels at 0 dB for the run, then restore them.

    The desktop volume of the pedal output is a hardware volume: the pedal applies it to every USB channel, so at 40 %
    a reamp enters the rig 24 dB too low (measured 2026-12-21). Channels 1/2 (computer sound) are left alone.
    """
    sink = _pedal_sink()
    if sink is None:
        notes.append(
            "Couldn't read the pedal output's volume (pactl): the reamp level may be off."
        )
        yield
        return
    chans = sink["channel_map"].split(",")
    before = [sink["volume"][c]["value"] for c in chans]
    idx = [c - 1 for c in REAMP_OUT]
    if all(before[i] == UNITY for i in idx):
        yield
        return
    after = [UNITY if i in idx else v for i, v in enumerate(before)]
    was = ", ".join(sink["volume"][chans[i]]["db"] for i in idx)
    _set_sink_volume(sink["name"], after)
    notes.append(
        f"Set the pedal output's channels {REAMP_OUT} to 0 dB for this run (were {was}), then restored them."
    )
    try:
        yield
    finally:
        _set_sink_volume(sink["name"], before)


def _write(path: Path, x: np.ndarray) -> None:
    sf.write(path, x, SR, subtype="PCM_24")


def _write_info(out: Path, info: dict) -> None:
    (out / "take.json").write_text(json.dumps(info, indent=2) + "\n")


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


# --- latency -----------------------------------------------------------------------------------


def _save_latency(lat: dict) -> None:
    cfg = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}
    cfg["latency"] = lat
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n")


def _onset(x: np.ndarray, ratio: float = 0.3) -> int | None:
    """First sample reaching `ratio` of the peak, or None when the peak isn't 30 dB over the window's start."""
    a = np.abs(x)
    peak = float(a.max())
    floor = float(np.sqrt(np.mean(np.square(a[: len(a) // 20])))) + 1e-9
    if peak < floor * 10 ** (30 / 20):
        return None
    return int(np.argmax(a >= ratio * peak))


def measure_latency(
    clicks: int = 10,
    period: float = 0.5,
    level_db: float = -6.0,
    keep: Path | None = None,
) -> dict:
    """Play clicks on REAMP_OUT, find them on the processed and dry inputs and save the round-trip delay.

    Needs Reamp mode on. Use a clean rig: a gate, delay or reverb can move or hide the onset.
    """
    dev = find_device(duplex=True)
    step = int(period * SR)
    play = np.zeros((step * (clicks + 2), 2), dtype="float32")
    starts = [step * (k + 1) for k in range(clicks)]
    for s in starts:
        play[s, :] = 10 ** (level_db / 20)
    notes: list[str] = []
    with unity_reamp_volume(notes):
        rec, xruns = _capture(dev, len(play), play)
    if keep:
        keep.mkdir(parents=True, exist_ok=True)
        _write(keep / "capture.wav", rec)
        _write(keep / "played.wav", play)

    def delays(ch: int) -> list[int | None]:
        out = []
        for s in starts:
            # the window opens a little early so its start gives the noise floor
            pre = step // 10
            o = _onset(rec[s - pre : s + step - pre, ch])
            out.append(None if o is None else o - pre)
        return out

    per_proc, per_dry = delays(PROCESSED[0]), delays(DRY[0])
    proc = [d for d in per_proc if d is not None]
    dry = [d for d in per_dry if d is not None]
    if len(proc) < clicks:
        raise AudioError(
            f"Found {len(proc)}/{clicks} clicks on input 1 (processed)."
            f" Is Reamp mode on, and does USB out {REAMP_OUT} feed it? Rig too quiet or gated?"
            f" Peaks: {levels(rec[:, :4])['peak_db']} dBFS"
        )
    spread = max(proc) - min(proc)
    samples = int(np.median(proc))
    lat = {
        "samples": samples,
        "ms": round(samples * 1000 / SR, 2),
        "spread_samples": spread,
        "dry_samples": int(np.median(dry)) if len(dry) == clicks else None,
        "per_click": per_proc,
        "per_click_dry": per_dry,
        "device": dev.name,
        "hostapi": dev.hostapi,
        "quantum": os.environ.get("PIPEWIRE_QUANTUM"),
        "out_channels": REAMP_OUT,
        "measured_at": _now(),
    }
    problems = []
    if spread > SR // 1000:
        problems.append(
            f"The delay varies by {spread} samples (> 1 ms) between clicks: not saved."
        )
    if xruns:
        problems.append(f"Dropouts during the measurement: {', '.join(xruns)}")
    if not problems:
        _save_latency(lat)
    return {
        "latency": lat,
        "warnings": notes,
        "problems": problems,
        "leak": _monitor_leak(rec, dev),
        "saved": not problems,
    }


# --- record and reamp --------------------------------------------------------------------------


def record(seconds: float, out: Path) -> dict:
    """Live take: processed.wav (in 1/2) and dry.wav (in 3/4)."""
    dev = find_device()
    rec, xruns = _capture(dev, int(seconds * SR))
    out.mkdir(parents=True, exist_ok=True)
    processed, dry = rec[:, PROCESSED], rec[:, DRY]
    _write(out / "processed.wav", processed)
    _write(out / "dry.wav", dry)
    problems = _problems(processed, "processed") + _problems(dry, "dry")
    if xruns:
        problems.append(f"Dropouts: {', '.join(xruns)}")
    info = {
        "kind": "live",
        "recorded_at": _now(),
        "seconds": seconds,
        "device": dev.name,
        "processed": levels(processed),
        "dry": levels(dry),
        "xruns": xruns,
    }
    _write_info(out, info)
    return {
        "out": out,
        "info": info,
        "problems": problems,
        "leak": _monitor_leak(rec, dev),
    }


def _lag(ref: np.ndarray, x: np.ndarray, max_ms: float = 50.0) -> float:
    """Lag of x behind ref in ms, by cross-correlation of the mono sums (positive: x is late)."""
    a, b = ref.mean(axis=1), x.mean(axis=1)
    n = 1 << (len(a) + len(b)).bit_length()
    c = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
    m = int(max_ms * SR / 1000)
    window = np.concatenate([c[-m:], c[: m + 1]])
    return (int(np.argmax(window)) - m) * 1000 / SR


MAX_DELAY = SR // 2  # the round trip is about 100 ms; search up to 500 ms


def _delay(ref: np.ndarray, x: np.ndarray) -> int:
    """Delay in samples (0..MAX_DELAY) of mono x behind mono ref, by cross-correlation."""
    n = 1 << (len(ref) + len(x)).bit_length()
    c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(ref, n)), n)
    return int(np.argmax(c[: MAX_DELAY + 1]))


def reamp(dry_wav: Path, out: Path) -> dict:
    """Play a dry track into the rig (Reamp mode) and record the processed result.

    PipeWire starts playback and capture independently, so the round trip changes by a few ms between runs (but not
    within one, given the shared clock.name, docs/setup-linux.md). Each run therefore measures its own delay: in Reamp
    mode the pedal returns its USB input on inputs 3/4, which we find in the capture by cross-correlation with the track
    we played. Trimming by that delay keeps processed.wav as far behind dry.wav as in a live take.
    """
    dev = find_device(duplex=True)
    src, sr = sf.read(dry_wav, dtype="float32", always_2d=True)
    if sr != SR:
        raise AudioError(f"{dry_wav} is {sr} Hz; the pedal runs at {SR} Hz.")
    if src.shape[1] == 1:
        src = np.repeat(src, 2, axis=1)
    src = src[:, :2]
    if rms_db(src) < SILENT_DB:
        raise AudioError(f"{dry_wav} is silent.")
    # tail: room for the delay plus half a second of reverb/delay trails
    play = np.concatenate([src, np.zeros((MAX_DELAY + SR // 2, 2), dtype="float32")])
    notes: list[str] = []
    with unity_reamp_volume(notes):
        rec, xruns = _capture(dev, len(play), play)
    ret = rec[:, DRY].mean(axis=1)
    if rms_db(ret) < SILENT_DB:
        raise AudioError(
            "Nothing came back on inputs 3/4: is the pedal's USB mode set to Reamp?"
        )
    ref = src.mean(axis=1)
    d = _delay(ref, ret)
    # in Reamp mode the in 3/4 return is the rig's input: at unity it matches the dry track's level
    gain_db = round(rms_db(ret[d : d + len(ref)]) - rms_db(ref), 1)
    # the same delay on each half of the track shows it held for the whole take
    h = len(ref) // 2
    halves = [_delay(ref[:h], ret[: h + MAX_DELAY]), _delay(ref[h:], ret[h:])]
    processed = rec[d : d + len(src), PROCESSED]
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "processed.wav", processed)
    if dry_wav.resolve() != (out / "dry.wav").resolve():
        shutil.copyfile(dry_wav, out / "dry.wav")
    problems = _problems(processed, "processed")
    if xruns:
        problems.append(f"Dropouts: {', '.join(xruns)}")
    if max(halves) - min(halves) > SR // 1000:
        problems.append(f"The delay moved during the take: {halves} samples (halves).")
    if rms_db(processed) < SILENT_DB:
        problems.append("The processed track is silent: is the rig muted?")
    if abs(gain_db) > 1.0:
        problems.append(
            f"The rig got the dry track {gain_db:+.1f} dB off its recorded level: the tone won't match a live take."
        )
    info = {
        "kind": "reamp",
        "recorded_at": _now(),
        "source": str(dry_wav),
        "device": dev.name,
        "delay_samples": d,
        "delay_halves_samples": halves,
        "return_gain_db": gain_db,
        "processed": levels(processed),
        "xruns": xruns,
    }
    original = dry_wav.parent / "processed.wav"
    if original.exists() and original.resolve() != (out / "processed.wav").resolve():
        ref2, _ = sf.read(original, dtype="float32", always_2d=True)
        n = min(len(ref2), len(processed))
        info["lag_vs_original_ms"] = round(_lag(ref2[:n], processed[:n]), 2)
    _write_info(out, info)
    return {
        "out": out,
        "info": info,
        "warnings": notes,
        "problems": problems,
        "leak": _monitor_leak(rec, dev),
    }
