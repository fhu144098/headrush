"""Reference sounds (Epic 1): per guitar, a folder of WAVs I like.

`references/<guitar>/*.wav`. The display name comes from the file name, as samplefocus.com names them:
`clean-electric-guitar_116bpm_B_major.wav` -> "Clean electric guitar", bpm 116, key "B major".
Optional `references/<guitar>/notes.yaml` maps a file name to what I like in it.
"""

from __future__ import annotations

import re
from pathlib import Path

import soundfile as sf
import yaml

ROOT = Path(__file__).resolve().parents[2]
REFS = ROOT / "references"
AUDIO = {".wav", ".flac", ".aif", ".aiff", ".mp3", ".ogg"}

_BPM = re.compile(r"_(\d+(?:\.\d+)?)\s*bpm(?:_(.*))?$", re.IGNORECASE)


def parse_name(filename: str) -> dict:
    """Display name, bpm and key from a samplefocus-style file name."""
    stem = Path(filename).stem
    bpm = key = None
    m = _BPM.search(stem)
    if m:
        bpm = float(m.group(1))
        bpm = int(bpm) if bpm.is_integer() else bpm
        key = (m.group(2) or "").replace("_", " ").strip() or None
        stem = stem[: m.start()]
    name = re.sub(r"[-_]+", " ", stem).strip()
    name = name[:1].upper() + name[1:]
    return {"name": name or Path(filename).stem, "bpm": bpm, "key": key}


def guitars() -> list[str]:
    return sorted(p.name for p in REFS.iterdir() if p.is_dir()) if REFS.is_dir() else []


def listing(guitar: str) -> list[dict]:
    folder = REFS / guitar
    if not folder.is_dir():
        raise FileNotFoundError(f"no folder {folder.relative_to(ROOT)}")
    notes_file = folder / "notes.yaml"
    notes = (
        (yaml.safe_load(notes_file.read_text()) or {}) if notes_file.exists() else {}
    )
    out = []
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() not in AUDIO:
            continue
        entry = {"file": f.name, **parse_name(f.name), "notes": notes.get(f.name)}
        try:
            info = sf.info(f)
            entry |= {"seconds": round(info.duration, 1), "rate": info.samplerate}
        except (RuntimeError, sf.LibsndfileError):
            entry |= {"seconds": None, "rate": None}
        out.append(entry)
    return out
