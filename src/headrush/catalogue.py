"""Build a local catalogue of every rig by loading each one in turn and reading its state.

The device only exposes the *loaded* rig's chain/blocks, so we:
  1. remember the current rig + setlist, refuse if the rig has unsaved edits
  2. switch to "All Rigs" mode, load each rig, read Rig/Chain/blocks
  3. restore the original setlist + rig
Nothing is ever saved on the device.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from .client import HeadRush

RIGS = "/Evil/API/Rigs"
SETLISTS = "/Evil/API/Setlists"
BLOCKS = "/Evil/API/Blocks"
CHAIN = "/Evil/Engine/Patch/Chain"
RIG = "/Evil/Engine/Patch/Rig"
SLOTS = 14


def block_path(name: str) -> str:
    return "/Evil/Engine/Patch/" + name.replace(" ", "_")


def _wait_loaded(hr: HeadRush, rig_id: str, timeout: float = 10) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if hr.props(RIGS).get("loadedID") == rig_id:
            return True
        time.sleep(0.2)
    return False


def read_loaded_rig(hr: HeadRush, module_types: list[str]) -> dict:
    chain = hr.chain()
    slots = []
    for i in range(1, SLOTS + 1):
        t = chain.get(f"ModuleType{i}", 0)
        if not t:
            continue
        name = module_types[t]
        slots.append(
            {
                "slot": i,
                "block": name,
                "effectType": chain.get(f"EffectType{i}"),
                "params": hr.props(block_path(name)),
            }
        )
    return {"rig": hr.rig(), "chain": chain, "blocks": slots}


def setlist_membership(hr: HeadRush) -> dict[str, list[str]]:
    sl = hr.props(SETLISTS)
    member: dict[str, list[str]] = {}
    for sid, sname in zip(sl["SetlistIds"], sl["SetlistNames"]):
        data = json.loads(hr.call(SETLISTS, "getSetlist", sid))
        rigs = data.get("rigs") or [
            r for song in data.get("songs", []) for r in song.get("rigs", [])
        ]
        for rid in rigs:
            member.setdefault(rid, []).append(sname)
    return member


def scan(hr: HeadRush, out: Path, settle: float = 0.6) -> None:
    rigs = hr.props(RIGS)
    if rigs.get("dirty"):
        sys.exit("Current rig has unsaved edits - save or discard on the device first.")
    sl = hr.props(SETLISTS)
    orig = {
        "rig_id": rigs["loadedID"],
        "rig_name": rigs["loadedName"],
        "sr_id": rigs.get("loadedSrID", ""),
        "setlist_id": sl.get("loadedID", ""),
    }
    print(
        f"Original: {orig['rig_name']} (setlist: {sl.get('loadedName') or 'All Rigs'})"
    )

    module_types = hr.props(BLOCKS)["ModuleTypes"]
    membership = setlist_membership(hr)

    catalogue = {
        "scanned_at": datetime.now(UTC).isoformat(),
        "host": hr.host,
        "rigs": [],
        "block_meta": {},
        "errors": [],
    }

    try:
        if orig["setlist_id"]:
            hr.call(SETLISTS, "loadSetlist", "", True)
            time.sleep(1)
        rigs = hr.props(RIGS)
        entries = list(
            zip(rigs["AllRigIds"], rigs["AllRigNames"], rigs["AllRigColors"])
        )
        for n, (rid, name, colour) in enumerate(entries, 1):
            print(f"[{n:2}/{len(entries)}] {name}", flush=True)
            try:
                hr.call(RIGS, "loadRigConfirm", rid, "")
                if not _wait_loaded(hr, rid):
                    raise TimeoutError("rig did not load")
                time.sleep(settle)
                if hr.props(RIGS).get("dirty"):
                    raise RuntimeError("rig became dirty after load?")
                data = read_loaded_rig(hr, module_types)
                for b in data["blocks"]:
                    if b["block"] not in catalogue["block_meta"]:
                        catalogue["block_meta"][b["block"]] = hr.meta(
                            block_path(b["block"])
                        )
                catalogue["rigs"].append(
                    {
                        "id": rid,
                        "name": name,
                        "colour": colour,
                        "setlists": membership.get(rid, []),
                        **data,
                    }
                )
            except Exception as e:  # noqa: BLE001 - keep going, record the failure
                print(f"   ! {e}", file=sys.stderr)
                catalogue["errors"].append({"id": rid, "name": name, "error": str(e)})
    finally:
        print("Restoring original rig/setlist...")
        if orig["setlist_id"]:
            hr.call(SETLISTS, "loadSetlist", orig["setlist_id"], True)
            time.sleep(1)
        hr.call(RIGS, "loadRigConfirm", orig["rig_id"], orig["sr_id"])
        ok = _wait_loaded(hr, orig["rig_id"])
        print(
            f"Restored: {hr.props(RIGS)['loadedName']}"
            if ok
            else "! restore not confirmed"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(catalogue, indent=1, ensure_ascii=False))
        print(
            f"Wrote {out} ({len(catalogue['rigs'])} rigs, {len(catalogue['errors'])} errors)"
        )
    from .decode import write_markdown

    md = out.with_name("rigs.md")
    write_markdown(out, md)
    print(f"Wrote {md}")
