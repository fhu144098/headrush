"""Block reference, style recipes and the rating log.

- knowledge/blocks.yaml: one hand-written entry per block type (see the header of that file)
- knowledge/recipes/*.yaml: style recipes in real units
- data/log.jsonl: one JSON object per rated tone (full snapshot of the loaded rig)

Nothing here writes to the pedal. `rate` only reads the loaded rig.
"""

from __future__ import annotations

import difflib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import yaml

from .decode import _denorm, bpm, summarise_block

ROOT = Path(__file__).resolve().parents[2]
BLOCKS_FILE = ROOT / "knowledge" / "blocks.yaml"
RECIPES_DIR = ROOT / "knowledge" / "recipes"
CATALOGUE_FILE = ROOT / "data" / "catalogue.json"
LOG_FILE = ROOT / "data" / "log.jsonl"

_ALGOS = {
    1: "dB",
    2: "volume",
    4: "time bi-squared",
    5: "squared",
    6: "exponential",
    7: "mixer gain",
    8: "H3 volume",
    9: "fader",
    10: "reverb time",
}
_HIDDEN = ("Slt", "Colour", "PresetName", "FileMissing")
_INTERNAL = {"disabled", "labels", "order"}


# --------------------------------------------------------------------------- loading


def load_blocks() -> dict:
    return yaml.safe_load(BLOCKS_FILE.read_text())


def load_block_meta() -> dict:
    if not CATALOGUE_FILE.exists():
        return {}
    return json.loads(CATALOGUE_FILE.read_text()).get("block_meta", {})


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def resolve(name: str, choices: list[str]) -> str:
    """Match a user-typed name (any case, spaces/underscores/dashes ignored)."""
    if name in choices:
        return name
    by_norm = {_norm(c): c for c in choices}
    if (hit := by_norm.get(_norm(name))) is not None:
        return hit
    partial = [c for c in choices if _norm(name) in _norm(c)]
    if len(partial) == 1:
        return partial[0]
    close = partial or difflib.get_close_matches(name, choices, n=5, cutoff=0.4)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise KeyError(f"Unknown name {name!r}.{hint}")


# --------------------------------------------------------------------------- schema display


def describe_schema(schema: dict) -> str:
    """Human-readable range of one property schema, in real units."""
    xo = schema.get("x-options") or {}
    if strings := xo.get("strings"):
        return "enum: " + ", ".join(strings)
    t = schema.get("type")
    if t == "boolean":
        return "on / off"
    if t == "string" or "minimum" not in schema:
        return t or "?"
    lo, hi = schema["minimum"], schema["maximum"]
    algo = xo.get("normalizeAlgo", 0)
    fmt = (xo.get("format") or "%.2f").replace("% .", "%.")
    try:
        lo_s, hi_s = fmt % _denorm(0.0, lo, hi, algo), fmt % _denorm(1.0, lo, hi, algo)
    except (TypeError, ValueError):
        lo_s, hi_s = f"{lo:g}", f"{hi:g}"
    curve = f" ({_ALGOS[algo]})" if algo in _ALGOS else ""
    return f"{lo_s} .. {hi_s}{curve}"


def schema_rows(meta: dict, all_params: bool = False) -> list[tuple[str, str]]:
    props = (meta or {}).get("properties", {})
    rows = []
    for k, s in props.items():
        if not all_params and (k.startswith(_HIDDEN) or k in _INTERNAL):
            continue
        ro = " [read-only]" if s.get("readOnly") else ""
        rows.append((k, describe_schema(s) + ro))
    return rows


# --------------------------------------------------------------------------- block lookup


def block_entry(blocks: dict, name: str) -> tuple[str, dict, str | None]:
    """Return (resolved name, entry, same_as target or None), following `same_as`."""
    key = resolve(name, list(blocks))
    entry = blocks[key]
    target = entry.get("same_as")
    if target:
        merged = dict(blocks[target])
        merged.update({k: v for k, v in entry.items() if k != "same_as"})
        return key, merged, target
    return key, entry, None


def format_block(name: str, all_params: bool = False) -> str:
    data = load_blocks()
    blocks, sources = data["blocks"], data.get("sources", {})
    key, entry, alias = block_entry(blocks, name)
    meta = load_block_meta().get(key)
    out = [f"# {key}" + (f"  (same as {alias})" if alias else "")]
    for field in ("category", "role", "inspired_by", "note"):
        if entry.get(field):
            out.append(f"{field}: {entry[field]}")
    for table in ("models", "mics"):
        if entry.get(table):
            out.append(f"{table}: {len(entry[table])} (use --models to list)")
    if entry.get("key_params"):
        out.append("\nKey parameters:")
        for kp in entry["key_params"]:
            out.append(
                f"  {kp['param']}  [{kp.get('label', '')}]  range {kp.get('range', '')}"
            )
            if kp.get("sweet_spot"):
                out.append(f"      -> {kp['sweet_spot']}")
    if entry.get("pitfalls"):
        out.append("\nPitfalls:")
        out += [f"  - {p}" for p in entry["pitfalls"]]
    if entry.get("sources"):
        out.append("\nSources:")
        for s in entry["sources"]:
            src = sources.get(s, {})
            out.append(f"  [{s}] {src.get('title', '?')} <{src.get('url', '')}>")
    out.append(f"\ntested: {entry.get('tested', False)}")
    if meta:
        out.append("\nSchema (from data/catalogue.json):")
        rows = schema_rows(meta, all_params)
        width = max(len(k) for k, _ in rows) if rows else 0
        out += [f"  {k:<{width}}  {d}" for k, d in rows]
    else:
        out.append("\n(no schema in data/catalogue.json for this block)")
    return "\n".join(out)


def format_models(name: str) -> str:
    _, entry, _ = block_entry(load_blocks()["blocks"], name)
    out = []
    for table in ("models", "mics"):
        for model, origin in (entry.get(table) or {}).items():
            out.append(f"{model:<34} {origin or '-'}")
    return "\n".join(out) or "(this block has no model table)"


# --------------------------------------------------------------------------- recipes


def recipe_names() -> list[str]:
    return sorted(p.stem for p in RECIPES_DIR.glob("*.yaml"))


def load_recipe(name: str) -> dict:
    key = resolve(name, recipe_names())
    return yaml.safe_load((RECIPES_DIR / f"{key}.yaml").read_text())


def recipe_files(recipe: dict, block_meta: dict) -> list[str]:
    """`block.param` of every file setting (NAM capture, IR) the recipe names."""
    from .files import file_params

    out = []
    for step in recipe.get("chain", []):
        props = (block_meta.get(step["block"]) or {}).get("properties", {})
        out += [
            f"{step['block']}.{k}"
            for k in file_params(props) & set(step.get("settings") or {})
        ]
    return out


def check_recipe(recipe: dict, block_meta: dict, files=None) -> list[str]:
    """Problems that would stop `headrush try` (same encoder as the real write).
    `files` (a files.PedalFiles) also checks that named captures/IRs are on the pedal;
    without it, file settings are not checked."""
    from .encode import encode_settings

    problems = []
    for step in recipe.get("chain", []):
        block = step["block"]
        meta = block_meta.get(block)
        if meta is None:
            problems.append(f"{block}: no schema in the catalogue (block name wrong?)")
            continue
        props = meta.get("properties", {})
        settings = step.get("settings") or {}
        if files is not None:
            settings, errors = files.resolve_settings(settings, props)
            problems += [f"{block}.{e}" for e in errors]
        _, errors = encode_settings(settings, props)
        problems += [f"{block}.{e}" for e in errors]
    return problems


def format_recipe(name: str, files=None) -> str:
    """`files`: a files.PedalFiles to check named captures/IRs, or None (pedal offline)."""
    r = load_recipe(name)
    out = [f"# {r.get('title', r['name'])}  ({r['name']})"]
    for field in ("targets", "guitar", "tempo", "background"):
        if r.get(field):
            v = r[field]
            out.append(f"{field}: {', '.join(v) if isinstance(v, list) else v}")
    out.append("\nChain:")
    for i, step in enumerate(r.get("chain", []), 1):
        out.append(f"  {i}. {step['block']}")
        if step.get("why"):
            out.append(f"     why: {step['why']}")
        for k, v in (step.get("settings") or {}).items():
            out.append(f"       {k} = {v}")
    for field in ("why_it_works",):
        if r.get(field):
            out.append(f"\nWhy it works: {r[field]}")
    for field in ("tele_notes",):
        if r.get(field):
            out.append("\nTele notes:")
            out += [f"  - {n}" for n in r[field]]
    if r.get("variations"):
        out.append("\nVariations:")
        for v in r["variations"]:
            out.append(f"  * {v['name']}: {v['change']}")
    out.append(
        f"\nSources: {', '.join(r.get('sources', []))}  (details: headrush block <name>)"
    )
    meta = load_block_meta()
    problems = check_recipe(r, meta, files)
    if files is None and (named := recipe_files(r, meta)):
        out.append(f"Not checked (pedal not reachable): files in {', '.join(named)}")
    out.append(f"tested: {r.get('tested', False)}")
    for t in r.get("trials") or []:
        out.append(
            f"  trial {t.get('date')}: {t.get('verdict')}. {t.get('notes', '').strip()}"
        )
    if problems:
        out.append("\nSchema check FAILED:")
        out += [f"  ! {p}" for p in problems]
    else:
        out.append("Schema check: all settings fit the block schemas.")
    return "\n".join(out)


# --------------------------------------------------------------------------- rating log


def make_rating(
    snapshot: dict,
    rigs: dict,
    score: int,
    notes: str,
    tags: list[str],
    recipe: str | None,
    block_meta: dict,
) -> dict:
    """Build one log entry. `snapshot` is catalogue.read_loaded_rig() output."""
    if not 1 <= score <= 5:
        raise ValueError("score must be 1..5")
    summary = []
    tempo = bpm(snapshot.get("rig", {}))
    for b in snapshot["blocks"]:
        on = "ON " if b["params"].get("On", True) else "off"
        args = ", ".join(summarise_block(b, block_meta.get(b["block"], {}), tempo))
        summary.append(f"{b['slot']:>2} {on} {b['block']}: {args}")
    return {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "score": score,
        "notes": notes,
        "tags": tags,
        "recipe": recipe,
        "rig": {
            "id": rigs.get("loadedID"),
            "name": rigs.get("loadedName"),
            "dirty": rigs.get("dirty"),
        },
        "summary": summary,
        "snapshot": snapshot,
    }


def append_log(entry: dict, path: Path = LOG_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_log(path: Path = LOG_FILE) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def format_log(entries: list[dict], verbose: bool = False) -> str:
    out = []
    for e in entries:
        rig = e["rig"]
        dirty = " (unsaved edits)" if rig.get("dirty") else ""
        tags = f"  #{' #'.join(e['tags'])}" if e.get("tags") else ""
        recipe = f"  recipe={e['recipe']}" if e.get("recipe") else ""
        out.append(
            f"{e['at']}  {'*' * e['score']:<5}  {rig.get('name')}{dirty}{recipe}{tags}"
        )
        if e.get("notes"):
            out.append(f"    {e['notes']}")
        if verbose:
            out += [f"      {s}" for s in e.get("summary", [])]
    return "\n".join(out) or "(no ratings yet)"


__all__ = [
    "append_log",
    "check_recipe",
    "format_block",
    "format_log",
    "format_models",
    "format_recipe",
    "load_block_meta",
    "make_rating",
    "read_log",
    "recipe_files",
    "recipe_names",
]
