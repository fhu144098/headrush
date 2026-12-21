"""One setlist per guitar, created and filled by this tool.

Safety (the one exception to "never overwrite a setlist", agreed 2026-12-21):
  - `new` only creates: fresh id, and the name must be free.
  - `add` only edits a setlist this tool created (listed in data/setlists.json), and saves
    its previous JSON to data/setlists/ first. It only appends a rig; nothing is removed.

Format (when the pedal's `hasSongView` is off, as here: getSetlist answers with `rigs`):
  saveSetlist(json {"id", "name", "data": [{"id": rigId, "order": i}]}, newName)
  New setlist: fresh uuid, name "", the name in `newName`. Edit: same id and name, newName "".
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .catalogue import RIGS, SETLISTS
from .client import HeadRush
from .session import Aborted, Confirm, SessionError

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "data" / "setlists.json"
BACKUP_DIR = ROOT / "data" / "setlists"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def created() -> list[dict]:
    """Setlists this tool created: [{"id", "name", "at"}]."""
    return json.loads(REGISTRY.read_text())["created"] if REGISTRY.exists() else []


def _register(entry: dict) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(
        json.dumps({"created": [*created(), entry]}, indent=1, ensure_ascii=False)
    )


def listing(hr: HeadRush) -> list[dict]:
    """Setlists on the pedal: name, id, rig count, loaded, made by this tool."""
    sl = hr.props(SETLISTS)
    ours = {c["id"] for c in created()}
    return [
        {
            "id": sid,
            "name": name,
            "count": count,
            "loaded": sid == sl.get("loadedID"),
            "ours": sid in ours,
        }
        for sid, name, count in zip(
            sl["SetlistIds"], sl["SetlistNames"], sl["SetlistCounts"]
        )
    ]


def _read(hr: HeadRush, sid: str) -> dict:
    data = json.loads(hr.call(SETLISTS, "getSetlist", sid))
    if "songs" in data:
        raise SessionError(
            "this setlist uses song view; only plain rig lists are handled"
        )
    return data


def new(hr: HeadRush, name: str, confirm: Confirm) -> dict:
    """Create an empty setlist with a fresh id. Refuses a name already in use."""
    name = name.strip()
    if not name:
        raise SessionError("empty name")
    sl = hr.props(SETLISTS)
    if name.casefold() in {n.strip().casefold() for n in sl["SetlistNames"]}:
        raise SessionError(f"a setlist named {name!r} already exists; pick a new name")
    sid = str(uuid.uuid4())
    if not confirm(f"Create a NEW, empty setlist {name!r}"):
        raise Aborted
    ret = hr.call(
        SETLISTS, "saveSetlist", json.dumps({"id": sid, "name": "", "data": []}), name
    )
    time.sleep(1)
    sl = hr.props(SETLISTS)
    ids = [i for i, n in zip(sl["SetlistIds"], sl["SetlistNames"]) if n == name]
    if len(ids) != 1:
        raise SessionError(f"saveSetlist answered {ret!r} but {name!r} isn't listed")
    entry = {"id": ids[0], "name": name, "at": _now()}
    _register(entry)
    return {**entry, "loaded": sl.get("loadedName")}


def _ours(hr: HeadRush, setlist: str | None) -> tuple[dict, dict]:
    """(registry entry, pedal listing row) of a setlist this tool created."""
    from .knowledge import resolve

    rows = {r["id"]: r for r in listing(hr)}
    mine = [c for c in created() if c["id"] in rows]
    if not mine:
        raise SessionError(
            "no setlist made by this tool yet: `headrush setlist new <name>`"
        )
    if setlist is None:
        if len(mine) > 1:
            names = ", ".join(rows[c["id"]]["name"] for c in mine)
            raise SessionError(f"several setlists are ours ({names}): pass --to <name>")
        entry = mine[0]
    else:
        by_name = {rows[c["id"]]["name"]: c for c in mine}
        try:
            entry = by_name[resolve(setlist, list(by_name))]
        except KeyError as e:
            raise SessionError(
                f"{setlist!r} is not a setlist this tool created ({', '.join(by_name)});"
                " other setlists are never edited"
            ) from e
    return entry, rows[entry["id"]]


def add(hr: HeadRush, rig: str, confirm: Confirm, setlist: str | None = None) -> dict:
    """Append a rig to a setlist this tool created. Backs up the old JSON first."""
    from .knowledge import resolve

    entry, row = _ours(hr, setlist)
    data = _read(hr, entry["id"])
    if data.get("readonly"):
        raise SessionError(f"{row['name']!r} is read-only on the pedal")
    rigs = hr.props(RIGS)
    try:
        rig_name = resolve(rig, rigs["AllRigNames"])
    except KeyError as e:
        raise SessionError(str(e).strip("\"'")) from e
    rig_id = rigs["AllRigIds"][rigs["AllRigNames"].index(rig_name)]
    current = list(data.get("rigs") or [])
    if rig_id in current:
        raise SessionError(f"{rig_name!r} is already in {row['name']!r}")
    names = data.get("rig_names") or []
    if not confirm(
        f"Add {rig_name!r} to the setlist {row['name']!r}"
        f" (now: {', '.join(names) or 'empty'}). The old setlist is saved to {BACKUP_DIR}/."
    ):
        raise Aborted
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = _now().replace(":", "").replace("+0000", "Z")
    safe = "".join(c if c.isalnum() else "-" for c in row["name"])
    backup = BACKUP_DIR / f"{stamp}-{safe}.json"
    backup.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    want = [*current, rig_id]
    payload = {
        "id": entry["id"],
        "name": row["name"],
        "data": [{"id": r, "order": i} for i, r in enumerate(want)],
    }
    hr.call(SETLISTS, "saveSetlist", json.dumps(payload), "")
    time.sleep(1)
    after = _read(hr, entry["id"])
    problems = [] if after.get("rigs") == want else [f"setlist reads back {after}"]
    return {
        "setlist": row["name"],
        "rigs": after.get("rig_names", []),
        "backup": backup,
        "problems": problems,
    }


__all__ = ["add", "created", "listing", "new"]
