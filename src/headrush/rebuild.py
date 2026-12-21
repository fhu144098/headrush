"""Rebuild a catalogued rig onto the pedal's *currently loaded* rig buffer.

Does not save anything: call Rigs.saveRigAs afterwards to keep the result.
Not covered (not in the catalogue): footswitch / expression-pedal assignments.
"""

from __future__ import annotations

import time

from .catalogue import CHAIN, RIG, SLOTS, block_path
from .client import HeadRush
from .decode import fmt_value, synced_pairs

_SKIP = {"order", "labels", "disabled"}


def writable(params: dict, meta: dict) -> dict:
    props = (meta or {}).get("properties", {})
    return {
        k: v
        for k, v in params.items()
        if k in props
        and k not in _SKIP
        and not k.startswith("FileMissing")  # status set by the pedal
        and v != "__potential_double__"  # pedal placeholder, not a file
        and not props[k].get("readOnly")
        and not isinstance(v, (list, dict))
    }


def _is_enum(schema: dict) -> bool:
    return schema.get("type") == "integer" and bool(
        (schema.get("x-options") or {}).get("strings")
    )


def write_block(
    hr: HeadRush, name: str, vals: dict, meta: dict, settle: float = 0.15
) -> None:
    """Write raw values to one block. Model/type enums go first, in their own PUT, so a
    model change can't override the knob values written after it."""
    props = (meta or {}).get("properties", {})
    enums = {k: v for k, v in vals.items() if _is_enum(props.get(k, {}))}
    rest = {k: v for k, v in vals.items() if k not in enums}
    for part in (enums, rest):
        if part:
            hr.set_props(block_path(name), part)
            time.sleep(settle)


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
        meta = block_meta.get(b["block"], {})
        write_block(hr, b["block"], writable(b["params"], meta), meta, settle)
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


def chain_ids(chain: dict) -> list[int]:
    return [chain.get(f"ModuleType{i}", 0) for i in range(1, SLOTS + 1)]


# The pedal's "no file" values for an unused second capture slot: it reports
# "__potential_double__" for a rig in memory and "" right after a reload.
_NO_FILE = {"", "__potential_double__"}


def same_value(want, got, schema: dict | None) -> bool:
    if want in _NO_FILE and got in _NO_FILE:
        return True
    if isinstance(want, float) and isinstance(got, (int, float)):
        if abs(want - got) <= 1e-4:
            return True
        return schema is not None and fmt_value(want, schema) == fmt_value(got, schema)
    return want == got


def _unused_free_params(params: dict, props: dict) -> set[str]:
    """Free time/rate params the pedal ignores because their sync flag is on."""
    return {
        free
        for free, (_, flag) in synced_pairs(props).items()
        if flag and params.get(flag)
    }


def block_changes(want: dict, got: dict, block_meta: dict) -> dict[str, dict]:
    """{block: {param: wanted raw value}} for every writable param that differs.
    Both arguments are catalogue.read_loaded_rig() style states."""
    got_blocks = {b["block"]: b["params"] for b in got["blocks"]}
    out: dict[str, dict] = {}
    for b in want["blocks"]:
        meta = block_meta.get(b["block"], {})
        props = meta.get("properties", {})
        cur = got_blocks.get(b["block"], {})
        skip = _unused_free_params(b["params"], props)
        diff = {
            k: v
            for k, v in writable(b["params"], meta).items()
            if k not in skip and not same_value(v, cur.get(k), props.get(k))
        }
        if diff:
            out[b["block"]] = diff
    return out


def diff_states(want: dict, got: dict, block_meta: dict) -> list[str]:
    """Readable differences between two read_loaded_rig() states (empty = identical)."""
    out = []
    for i, (a, b) in enumerate(
        zip(chain_ids(want["chain"]), chain_ids(got["chain"])), 1
    ):
        if a != b:
            out.append(f"slot {i}: want module {a} got {b}")
    if want["chain"].get("Routing") != got["chain"].get("Routing"):
        out.append(
            f"Routing: want {want['chain'].get('Routing')} got {got['chain'].get('Routing')}"
        )
    got_blocks = {b["block"]: b["params"] for b in got["blocks"]}
    for name, diff in block_changes(want, got, block_meta).items():
        props = block_meta.get(name, {}).get("properties", {})
        for k, v in diff.items():
            g = got_blocks.get(name, {}).get(k)
            out.append(
                f"{name}.{k}: want {fmt_value(v, props.get(k))}"
                f" got {fmt_value(g, props.get(k))}"
            )
    return out
