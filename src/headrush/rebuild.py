"""Rebuild a catalogued rig onto the pedal's *currently loaded* rig buffer.

Does not save anything: call Rigs.saveRigAs afterwards to keep the result.
Not covered (not in the catalogue): footswitch / expression-pedal assignments.
"""

from __future__ import annotations

import time

from .catalogue import CHAIN, RIG, SLOTS, block_path
from .client import HeadRush

_SKIP = {"order", "labels", "disabled"}


def writable(params: dict, meta: dict) -> dict:
    props = (meta or {}).get("properties", {})
    return {
        k: v
        for k, v in params.items()
        if k in props
        and k not in _SKIP
        and not props[k].get("readOnly")
        and not isinstance(v, (list, dict))
    }


def apply_entry(
    hr: HeadRush, entry: dict, block_meta: dict, settle: float = 0.15
) -> None:
    want = [entry["chain"].get(f"ModuleType{i}", 0) for i in range(1, SLOTS + 1)]
    # clear first so moving a block between slots never collides with itself
    for i in range(1, SLOTS + 1):
        if hr.chain().get(f"ModuleType{i}", 0):
            hr.set_props(CHAIN, {f"ModuleType{i}": 0})
            time.sleep(settle)
    for i, t in enumerate(want, 1):
        if t:
            hr.set_props(CHAIN, {f"ModuleType{i}": t})
            time.sleep(settle)
    for k in ("Routing", "DoubleSwitch"):
        if k in entry["chain"]:
            hr.set_props(CHAIN, {k: entry["chain"][k]})
    for b in entry["blocks"]:
        vals = writable(b["params"], block_meta.get(b["block"], {}))
        hr.set_props(block_path(b["block"]), vals)
        time.sleep(settle)
    rig_vals = {
        k: v
        for k, v in entry["rig"].items()
        if k in ("Tempo", "TempoFromMaster", "MIDIOut", "RigCurPedalAB")
    }
    hr.set_props(RIG, rig_vals)


def diff_loaded(hr: HeadRush, entry: dict, block_meta: dict) -> list[str]:
    out = []
    now = hr.chain()
    for i in range(1, SLOTS + 1):
        a, b = entry["chain"].get(f"ModuleType{i}", 0), now.get(f"ModuleType{i}", 0)
        if a != b:
            out.append(f"slot {i}: want {a} got {b}")
    for blk in entry["blocks"]:
        cur = hr.props(block_path(blk["block"]))
        for k, v in writable(blk["params"], block_meta.get(blk["block"], {})).items():
            c = cur.get(k)
            if isinstance(v, float) and isinstance(c, (int, float)):
                if abs(v - c) > 1e-4:
                    out.append(f"{blk['block']}.{k}: want {v} got {c}")
            elif v != c:
                out.append(f"{blk['block']}.{k}: want {v!r} got {c!r}")
    return out
