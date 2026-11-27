"""Turn raw catalogue values (normalised 0..1) into human units using the block schemas.

The scaling curves are ported from the web UI bundle (`normalizeAlgo` in x-options).
"""

from __future__ import annotations

import json
import math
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


def fmt_value(value, schema: dict | None) -> str:
    if schema is None:
        return json.dumps(value, ensure_ascii=False)
    xo = schema.get("x-options") or {}
    if isinstance(value, bool):
        return "on" if value else "off"
    if (strings := xo.get("strings")) and isinstance(value, int):
        return strings[value] if 0 <= value < len(strings) else str(value)
    if isinstance(value, (int, float)) and schema.get("type") == "number":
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


def summarise_block(block: dict, meta: dict) -> list[str]:
    props = (meta or {}).get("properties", {})
    p = block["params"]
    doubled = bool(p.get("DoubleMode") or p.get("Doubling"))
    out = []
    for k, v in p.items():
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
        tempo = r["rig"].get("Tempo")
        lines.append(f"## {r['name']}\n")
        lines.append(f"Setlists: {', '.join(r['setlists']) or '-'}  ")
        lines.append(f"Routing: {r['chain'].get('Routing')}  · Tempo (raw): {tempo}\n")
        for b in r["blocks"]:
            on = "ON " if b["params"].get("On", True) else "off"
            preset = b["params"].get("PresetName") or ""
            head = f"- **{b['block']}** [{on}]" + (f" _{preset}_" if preset else "")
            lines.append(
                head + ": " + ", ".join(summarise_block(b, meta.get(b["block"], {})))
            )
        lines.append("")
    out.write_text("\n".join(lines))
