"""Real units -> normalised 0..1 values: the inverse of `decode`.

    encode("60 %", schema)            -> 0.6
    encode("4.8 kHz", schema)         -> curve-inverted Hz
    encode("64 Black Lux Norm", ...)  -> enum index
    encode_settings({"Delay": "1/8"}, props) -> {"Sync": True, "Delay_Synced": 7}

Values may be strings with a unit ("-65 dB", "350ms", "6:1", "4.8k"), bare numbers
(taken in the schema's own unit), enum names, or on/off. Out-of-range values raise,
they are never clamped silently.
"""

from __future__ import annotations

import math
import re

from .decode import _FE, _FS, _FT, _MG, _denorm, fmt_unit, synced_pairs

# --------------------------------------------------------------------------- curves


def _norm_inv(real: float, lo: float, hi: float, algo: int) -> float:
    """Inverse of decode._denorm: real value -> normalised value (may fall outside 0..1)."""
    match algo:
        case 1:  # Db: lo..0 on the lower half, 0..hi on the upper half
            if real <= 0:
                return 0.5 if lo == 0 else (1 - real / lo) / 2
            return 0.5 + real / (2 * hi)
        case 2:  # Volume
            return 10 ** (real / 20)
        case 4:  # TimeBiSquared
            n = math.copysign(math.sqrt(abs(real) / hi), real)
            return (n + 1) / 2
        case 5:  # Squared
            x = (real - lo) / (hi - lo)
            return math.copysign(math.sqrt(abs(x)), x)
        case 6:  # Exponential
            if lo > 0:
                if real <= 0:
                    return -1.0
                return math.log(real / lo) / math.log(hi / lo)
            return (real - lo) / (hi - lo)
        case 7:  # MixerGain
            return math.log(real / _MG + 1) / 4.515 if real > -_MG else -1.0
        case 8:  # H3Volume
            return 10 ** ((real - hi) / 20)
        case 9:  # AllenHeathFaderVolume
            if real <= _FT:
                return real / _FS
            return 1 - math.log10(real) / (0.05 * _FE)
        case 10:  # H3ReverbTime
            return 1.0 if real >= 145 else (real - 0.45) / (real + 1)
        case _:  # Linear
            return (real - lo) / (hi - lo)


# --------------------------------------------------------------------------- parsing

_NUM = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(?::\s*1\b)?\s*([a-zA-Z%]*)\s*$"
)
# unit synonyms -> (canonical unit, factor to canonical)
_UNITS = {
    "": ("", 1.0),
    "%": ("%", 1.0),
    "db": ("dB", 1.0),
    "hz": ("Hz", 1.0),
    "k": ("Hz", 1000.0),
    "khz": ("Hz", 1000.0),
    "ms": ("ms", 1.0),
    "s": ("s", 1.0),
    "sec": ("s", 1.0),
    "deg": ("deg", 1.0),
    "bpm": ("BPM", 1.0),
    "in": ("inches", 1.0),
    "inches": ("inches", 1.0),
}
# conversions between canonical units: (from, to) -> factor
_CONVERT = {("s", "ms"): 1000.0, ("ms", "s"): 0.001}
_TRUE = {"on", "true", "yes", "1"}
_FALSE = {"off", "false", "no", "0"}


def _canon(unit: str) -> tuple[str, float]:
    u = unit.strip().lower()
    if u not in _UNITS:
        raise ValueError(f"unknown unit {unit!r}")
    return _UNITS[u]


def parse_number(value, schema: dict) -> float:
    """A real value in the schema's display unit."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    m = _NUM.match(str(value))
    if not m:
        raise ValueError(f"can't read {value!r} as a number")
    real, unit = float(m.group(1)), m.group(2)
    if not unit:
        return real  # bare number: already in the schema's unit
    have, f = _canon(unit)
    want_raw = fmt_unit(schema)
    want, wf = _canon(want_raw) if want_raw.lower() in _UNITS else (want_raw, 1.0)
    real *= f
    if want and have != want:
        if (have, want) not in _CONVERT:
            raise ValueError(f"{value!r}: unit {unit} doesn't fit {want_raw}")
        real *= _CONVERT[(have, want)]
    return real / wf


def _display_step(schema: dict) -> float:
    """Half the smallest step the display format shows (%.1f -> 0.05)."""
    f = (schema.get("x-options") or {}).get("format") or ""
    m = re.search(r"\.(\d+)[a-zA-Z]", f)
    return 0.5 * 10 ** -(int(m.group(1)) if m else 0)


def _match_enum(value, strings: list[str]) -> int:
    s = str(value).strip()
    if s in strings:
        return strings.index(s)
    folded = [x.lower() for x in strings]
    if s.lower() in folded and folded.count(s.lower()) == 1:
        return folded.index(s.lower())
    key = re.sub(r"[^a-z0-9+\-/]", "", s.lower())
    loose = [re.sub(r"[^a-z0-9+\-/]", "", x.lower()) for x in strings]
    if key and loose.count(key) == 1:
        return loose.index(key)
    hits = [i for i, x in enumerate(loose) if key and key in x]
    if len(hits) == 1:
        return hits[0]
    near = ", ".join(strings[i] for i in hits[:6]) if hits else ", ".join(strings)
    raise ValueError(f"{value!r} not one of: {near}")


def encode(value, schema: dict | None):
    """Encode one real-unit value for one property schema. Raises ValueError."""
    if schema is None:
        raise ValueError("not in the block schema")
    if schema.get("readOnly"):
        raise ValueError("read-only")
    xo = schema.get("x-options") or {}
    t = schema.get("type")
    strings = xo.get("strings")
    if t == "boolean":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in _TRUE:
            return True
        if s in _FALSE:
            return False
        if strings and len(strings) == 2:  # e.g. A/B, Fixed/Current: index 1 = true
            return bool(_match_enum(value, strings))
        raise ValueError(f"{value!r} should be on/off")
    if strings:
        return _match_enum(value, strings)
    if t == "integer":
        real = parse_number(value, schema)
        lo, hi = schema.get("minimum", -math.inf), schema.get("maximum", math.inf)
        if real != int(real) or not lo <= real <= hi:
            raise ValueError(f"{value!r}: needs a whole number in {lo:g}..{hi:g}")
        return int(real)
    if t == "number" and "minimum" in schema:
        real = parse_number(value, schema)
        lo, hi = schema["minimum"], schema["maximum"]
        algo = xo.get("normalizeAlgo", 0)
        a, b = _denorm(0.0, lo, hi, algo), _denorm(1.0, lo, hi, algo)
        v = _norm_inv(real, lo, hi, algo)
        tol = _display_step(schema)
        if (
            v < 0 and abs(real - a) <= tol
        ):  # a displayed endpoint: "0.2" for 0.2000000003
            v = 0.0
        elif v > 1 and abs(real - b) <= tol:
            v = 1.0
        if not -1e-6 <= v <= 1 + 1e-6:
            u = fmt_unit(schema)
            raise ValueError(f"{value!r} outside {min(a, b):g}..{max(a, b):g} {u}")
        return min(1.0, max(0.0, v))
    if t == "string":
        return str(value)
    raise ValueError(f"can't encode a {t} property")


# --------------------------------------------------------------------------- block level


def encode_settings(settings: dict, props: dict) -> tuple[dict, list[str]]:
    """Encode a block's {param: real value}. Returns (raw values in write order, errors).

    A note value on a syncable param ("Delay: 1/8") turns sync on; a real time/rate
    ("Delay: 350 ms") turns it off. Writing `Delay_Synced` / `Sync` directly also works.
    """
    pairs = synced_pairs(props)
    raw: dict = {}
    errors: list[str] = []
    for param, value in settings.items():
        if param not in props and param.replace(" ", "") in props:
            param = param.replace(" ", "")
        try:
            if param in pairs:
                synced, flag = pairs[param]
                strings = (props[synced].get("x-options") or {}).get("strings", [])
                try:
                    v = encode(value, props[param])
                    if flag:
                        raw[flag] = False
                    raw[param] = v
                except ValueError as num_err:
                    try:
                        idx = _match_enum(value, strings)
                    except ValueError:
                        raise num_err from None
                    if flag:
                        raw[flag] = True
                    raw[synced] = idx
            else:
                raw[param] = encode(value, props.get(param))
        except ValueError as e:
            errors.append(f"{param}: {e}")
    return raw, errors


__all__ = ["encode", "encode_settings", "parse_number", "synced_pairs"]
