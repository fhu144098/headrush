"""Tone cards: knowledge/tones/<guitar>/<rig>.md, one per saved tone.

Three sections: "In my words" (the player's), "Chain" (generated from the loaded rig) and
"Why each choice" (one line per block). Re-running `card` on an existing card regenerates
only the Chain section; the other two are kept as written.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .decode import bpm, summarise_block

ROOT = Path(__file__).resolve().parents[2]
TONES_DIR = ROOT / "knowledge" / "tones"
WORDS, CHAIN, WHY = "In my words", "Chain", "Why each choice"


def card_path(guitar: str, rig_name: str) -> Path:
    safe = re.sub(r'[<>:"/\\|?*]', "-", rig_name).strip()
    return TONES_DIR / guitar.strip().lower().replace(" ", "-") / f"{safe}.md"


def chain_lines(snapshot: dict, block_meta: dict) -> list[str]:
    tempo = bpm(snapshot.get("rig", {}))
    out = []
    for i, b in enumerate(snapshot["blocks"], 1):
        off = "" if b["params"].get("On", True) else " (off)"
        args = ", ".join(summarise_block(b, block_meta.get(b["block"], {}), tempo))
        out.append(f"{i}. **{b['block']}**{off}: {args}")
    routing = snapshot["chain"].get("Routing", 0)
    if routing:
        out.append(f"\nRouting {routing} (not serial): see the pedal for the split.")
    return out or ["(empty chain)"]


def _sections(text: str) -> dict[str, str]:
    """{heading: body} for each `## heading` of a card."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return {h.strip(): body.strip() for h, body in zip(parts[1::2], parts[2::2])}


def write_card(
    guitar: str,
    rigs: dict,
    snapshot: dict,
    block_meta: dict,
    words: str | None = None,
) -> tuple[Path, bool]:
    """Write or refresh the card of the loaded rig. Returns (path, created)."""
    name = rigs.get("loadedName") or "unnamed"
    path = card_path(guitar, name)
    old = _sections(path.read_text()) if path.exists() else {}
    unsaved = " Written while the rig had unsaved edits." if rigs.get("dirty") else ""
    why = old.get(WHY) or "\n".join(f"- **{b['block']}**: " for b in snapshot["blocks"])
    text = "\n".join(
        [
            f"# {name}",
            "",
            f"Guitar: {guitar}. Rig on the pedal: {name!r}.",
            "",
            f"## {WORDS}",
            "",
            words or old.get(WORDS) or "(how it sounds and feels, in my words)",
            "",
            f"## {CHAIN}",
            "",
            (
                f"Read from the pedal on {date.today().isoformat()}"
                f" (`headrush card {guitar}` refreshes this section).{unsaved}"
            ),
            "",
            *chain_lines(snapshot, block_meta),
            "",
            f"## {WHY}",
            "",
            why,
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path, not old


__all__ = ["card_path", "write_card"]
