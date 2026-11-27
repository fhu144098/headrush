"""Turn raw catalogue values (normalised 0..1) into human units using the block schemas.

The scaling curves are ported from the web UI bundle (`normalizeAlgo` in x-options).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

_FT = 10 ** (0.05 * -14)  # AllenHeath fader constants
_FE = -14 / 0.75
_FS = _FT / 0.25
_MG = 0.044282303954338874


def _denorm(v: float, lo: float, hi: float, algo: int) -> float:
    match algo:
        case 1:  # Db
            return lo + 2 * v * -lo if v <= 0.5 else hi * (v - 0.5) * 2
        case 2:  # Volume
            return 20 * math.log10(max(v, 1e-10))
        case 4:  # TimeBiSquared
            n = 2 * v - 1
            return n * n * (-hi if n < 0 else hi)
        case 5:  # Squared
            return lo + (hi - lo) * v * v
        case 6:  # Exponential
            return (
                lo * math.exp(math.log(hi / lo) * v) if lo > 0 else lo + (hi - lo) * v
            )
        case 7:  # MixerGain
            return _MG * (math.exp(4.515 * v) - 1)
        case 8:  # H3Volume
            return hi + 20 * math.log10(max(v, 1e-10))
        case 9:  # AllenHeathFaderVolume
            return 10 ** (0.05 * (1 - v) * _FE) if v > 0.25 else v * _FS
        case 10:  # H3ReverbTime
            return 145 if v > 0.99 else (0.45 + v) / (1 - v)
        case _:  # Linear (and DelayRatio fallback)
            return lo + (hi - lo) * v


# Rig tempo schema (GET object-meta/Evil/Engine/Patch/Rig); not stored in the catalogue.
TEMPO_SCHEMA = {
    "maximum": 240.0,
    "minimum": 30.0,
    "type": "number",
    "x-options": {"format": "%.2f BPM"},
}


def bpm(rig: dict) -> float | None:
    t = rig.get("Tempo")
    return _denorm(float(t), 30.0, 240.0, 0) if isinstance(t, (int, float)) else None


def fmt_unit(schema: dict) -> str:
    """Display unit of a numeric schema: "%", "dB", "Hz", "ms"... ("" for ratios/plain)."""
    f = ((schema.get("x-options") or {}).get("format") or "").replace("%%", "\0")
    unit = re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", "", f, count=1)
    unit = unit.replace("\0", "%").strip()
    return "" if unit.startswith(":") else unit


def synced_pairs(props: dict) -> dict[str, tuple[str, str | None]]:
    """{free param: (synced enum param, sync flag)} for every tempo-syncable param.

    Delay <-> Delay_Synced (flag Sync), TremSpeed2 <-> TremSpeed_Synced2 (flag TremSync2),
    LFORate <-> LFORate_Synced (flag LFOSync).
    """
    flags = [
        k
        for k, s in props.items()
        if s.get("type") == "boolean" and "Sync" in k and "_Synced" not in k
    ]
    out = {}
    for synced in props:
        if "_Synced" not in synced:
            continue
        free = synced.replace("_Synced", "")
        best, score = None, -1
        for f in flags:
            i = f.index("Sync")
            prefix, tail = f[:i], f[i + 4 :]
            fits = free.startswith(prefix) and free.endswith(tail)
            if fits and len(prefix) + len(tail) > score:
                best, score = f, len(prefix) + len(tail)
        out[free] = (synced, best)
    return out


_NOTE = re.compile(r"^(\d+)/(\d+)([TD]?)$")


def note_beats(note: str) -> float | None:
    """Length of a note value in quarter-note beats: 1/8 -> 0.5, 1/4T -> 2/3, Bar -> 4."""
    if note == "Bar":
        return 4.0
    m = _NOTE.match(note)
    if not m:
        return None
    beats = 4 * int(m.group(1)) / int(m.group(2))
    return beats * {"T": 2 / 3, "D": 1.5, "": 1.0}[m.group(3)]


def fmt_synced(note: str, free_schema: dict | None, tempo: float | None) -> str:
    """'1/8' -> '1/8 (250 ms @ 120 BPM)' for a delay time, '1/8 (4.00 Hz ...)' for a rate."""
    beats = note_beats(note)
    if beats is None or not tempo:
        return note
    unit = fmt_unit(free_schema or {})
    sec = beats * 60 / tempo
    if unit == "Hz":
        return f"{note} ({1 / sec:.2f} Hz @ {tempo:.0f} BPM)"
    if unit in ("ms", "s", "sec"):
        return f"{note} ({sec * 1000:.0f} ms @ {tempo:.0f} BPM)"
    return note


def fmt_value(value, schema: dict | None) -> str:
    if schema is None:
        return json.dumps(value, ensure_ascii=False)
    xo = schema.get("x-options") or {}
    if isinstance(value, bool):
        return "on" if value else "off"
    if (strings := xo.get("strings")) and isinstance(value, int):
        return strings[value] if 0 <= value < len(strings) else str(value)
    if isinstance(value, (int, float)) and schema.get("type") == "number":
        if value < -1e-6 and "minimum" in schema:
            # -1.0 is the device's "not in use" sentinel: the param is tempo-synced
            return "synced"
        lo, hi = schema.get("minimum", 0.0), schema.get("maximum", 1.0)
        real = _denorm(float(value), lo, hi, xo.get("normalizeAlgo", 0))
        f = (xo.get("format") or "%.2f").replace("% .", "%.")
        try:
            return f % real
        except (TypeError, ValueError):
            return f"{real:.2f}"
    return json.dumps(value, ensure_ascii=False)


# Params that are mostly noise when browsing tones.
_SKIP_PREFIX = ("Slt", "Colour", "PresetName", "FileMissing", "Balance")
_SKIP = {"PreGain", "PostGain", "DoubleMode", "Doubling"}


def summarise_block(block: dict, meta: dict, tempo: float | None = None) -> list[str]:
    """Readable `param=value` list. Synced params show the note value the pedal uses
    (plus ms/Hz at `tempo` BPM) instead of the unused free value."""
    props = (meta or {}).get("properties", {})
    p = block["params"]
    doubled = bool(p.get("DoubleMode") or p.get("Doubling"))
    pairs = synced_pairs(props)
    synced_names = {s for s, _ in pairs.values()}
    out = []
    for k, v in p.items():
        if k in synced_names:
            continue
        if k in pairs:
            synced, flag = pairs[k]
            if flag and p.get(flag) and synced in p:
                note = fmt_value(p[synced], props.get(synced))
                if not doubled and k.endswith("2") and k[:-1] in p:
                    continue
                out.append(f"{k}={fmt_synced(note, props.get(k), tempo)}")
                continue
        if (
            k in _SKIP
            or k.startswith(_SKIP_PREFIX)
            or k in ("On", "order", "labels", "disabled")
        ):
            continue
        if isinstance(v, (list, dict)) or v == "":
            continue
        if not doubled and k.endswith("2") and k[:-1] in p:
            continue
        out.append(f"{k}={fmt_value(v, props.get(k))}")
    return out


def write_markdown(catalogue_path: Path, out: Path) -> None:
    c = json.loads(catalogue_path.read_text())
    meta = c["block_meta"]
    lines = [
        f"# HeadRush rig catalogue\n\nScanned {c['scanned_at']} · {len(c['rigs'])} rigs\n"
    ]
    for r in c["rigs"]:
        tempo = bpm(r["rig"])
        src = "global" if r["rig"].get("TempoFromMaster") else "rig"
        tempo_s = f"{tempo:.0f} BPM ({src})" if tempo else "?"
        lines.append(f"## {r['name']}\n")
        lines.append(f"Setlists: {', '.join(r['setlists']) or '-'}  ")
        lines.append(f"Routing: {r['chain'].get('Routing')}  · Tempo: {tempo_s}\n")
        for b in r["blocks"]:
            on = "ON " if b["params"].get("On", True) else "off"
            preset = b["params"].get("PresetName") or ""
            head = f"- **{b['block']}** [{on}]" + (f" _{preset}_" if preset else "")
            lines.append(
                head
                + ": "
                + ", ".join(summarise_block(b, meta.get(b["block"], {}), tempo))
            )
        lines.append("")
    out.write_text("\n".join(lines))
