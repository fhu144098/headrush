"""Experiment safely on the loaded rig: snapshot, tweak in real units, try recipes, undo, restore.

The session lives in data/session.json so it survives between CLI calls:
  - `snapshot`: the full loaded rig when the session started (the restore point)
  - `steps`: one entry per change, with the full rig state before and after it

Safety:
  - every write re-reads the device first. If the loaded rig changed (you switched
    rigs on the pedal), the session refuses to write.
  - undo/restore compare the device with the state after the last step. If you
    changed knobs on the pedal since then, they stop and list the differences
    (use force to override). tweak/try only report such changes: their undo point
    is the current state, so your pedal edits are kept in it.
  - nothing is ever saved, except `save_as` to a new, unused rig name.
  - every write goes through `confirm(plan)` first. Returning False aborts with no change.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from .catalogue import BLOCKS, RIGS, SETLISTS, SLOTS, block_path, read_loaded_rig
from .client import HeadRush
from .decode import bpm, fmt_value, summarise_block, synced_pairs
from .encode import encode_settings
from .rebuild import (
    apply_entry,
    block_changes,
    chain_ids,
    diff_states,
    same_value,
    write_block,
)

ROOT = Path(__file__).resolve().parents[2]
SESSION_FILE = ROOT / "data" / "session.json"
ARCHIVE_DIR = ROOT / "data" / "sessions"
CATALOGUE_FILE = ROOT / "data" / "catalogue.json"
SAVE_DIALOG = "/Evil/API/RigSaveDialog"

Confirm = Callable[[str], bool]


class SessionError(Exception):
    pass


class Aborted(SessionError):
    def __init__(self):
        super().__init__("aborted, nothing changed on the pedal")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def rig_info(rigs: dict) -> dict:
    return {
        "id": rigs.get("loadedID"),
        "name": rigs.get("loadedName"),
        "sr_id": rigs.get("loadedSrID", ""),
        "dirty": bool(rigs.get("dirty")),
    }


class Session:
    def __init__(self, hr: HeadRush, path: Path = SESSION_FILE):
        self.hr = hr
        self.path = path
        self.data: dict | None = json.loads(path.read_text()) if path.exists() else None
        self._module_types: list[str] | None = None
        self._catalogue_meta: dict | None = None
        self._files = None

    # ------------------------------------------------------------------ plumbing
    @property
    def active(self) -> bool:
        return self.data is not None

    def _save(self) -> None:
        assert self.data is not None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False))
        tmp.replace(self.path)

    def module_types(self) -> list[str]:
        if self._module_types is None:
            self._module_types = self.hr.props(BLOCKS)["ModuleTypes"]
        return self._module_types

    def meta(self, block: str) -> dict:
        """Block schema: session cache, then the catalogue, then the device."""
        cache = self.data.setdefault("block_meta", {}) if self.data else {}
        if block in cache:
            return cache[block]
        if self._catalogue_meta is None:
            self._catalogue_meta = (
                json.loads(CATALOGUE_FILE.read_text()).get("block_meta", {})
                if CATALOGUE_FILE.exists()
                else {}
            )
        m = self._catalogue_meta.get(block) or self.hr.meta(block_path(block))
        cache[block] = m
        return m

    def metas(self, *states: dict) -> dict:
        names = {b["block"] for s in states for b in s["blocks"]}
        return {n: self.meta(n) for n in names}

    def read(self) -> dict:
        return read_loaded_rig(self.hr, self.module_types())

    def encode(self, settings: dict, props: dict) -> tuple[dict, list[str]]:
        """Real units -> raw values. File params (NAM capture, IR) may be a bare file name;
        they are resolved to the full path, and refused if the file isn't on the pedal."""
        from .files import PedalFiles, file_params

        errors: list[str] = []
        if file_params(props) & set(settings):
            if self._files is None:
                self._files = PedalFiles(self.hr)
            settings, errors = self._files.resolve_settings(settings, props)
        raw, more = encode_settings(settings, props)
        return raw, errors + more

    def _require(self) -> dict:
        if self.data is None:
            raise SessionError("no session: run `headrush snapshot` first")
        return self.data

    def check_rig(self) -> dict:
        """Re-read the device; refuse if another rig is loaded than the session's."""
        d = self._require()
        rigs = self.hr.props(RIGS)
        if rigs.get("loadedID") != d["rig"]["id"]:
            raise SessionError(
                f"the pedal now has {rigs.get('loadedName')!r} loaded, but this session is on "
                f"{d['rig']['name']!r}. Switch back on the pedal, or `headrush session --end`."
            )
        return rigs

    def last_state(self) -> dict:
        d = self._require()
        return d["steps"][-1]["after"] if d["steps"] else d["snapshot"]

    def drift(self, current: dict) -> list[str]:
        """Changes made outside this session (on the pedal) since the last step."""
        last = self.last_state()
        return diff_states(last, current, self.metas(last, current))

    # ------------------------------------------------------------------ lifecycle
    def start(self, confirm: Confirm | None = None) -> dict:
        """Snapshot the loaded rig (read-only)."""
        if self.data is not None:
            raise SessionError(
                f"a session on {self.data['rig']['name']!r} is already open "
                f"(started {self.data['started_at']}). `headrush session --end` first."
            )
        rigs = self.hr.props(RIGS)
        snap = self.read()
        self.data = {
            "started_at": _now(),
            "rig": rig_info(rigs),
            "snapshot": snap,
            "steps": [],
            "block_meta": {},
        }
        self.metas(snap)
        self._save()
        return self.data

    def _prepare(self) -> tuple[dict, list[str]]:
        """Re-read the device before a write: (Rigs state, outside changes since last step).
        Without a session nothing is checked yet; the snapshot is taken after confirmation."""
        if self.data is None:
            return self.hr.props(RIGS), []
        rigs = self.check_rig()
        return rigs, self.drift(self.read())

    def _begin(self) -> None:
        if self.data is None:
            self.start()

    def end(self) -> Path | None:
        """Close the session; it's archived in data/sessions/. Doesn't touch the pedal."""
        if self.data is None:
            return None
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        stamp = self.data["started_at"].replace(":", "").replace("+0000", "Z")
        safe = "".join(c if c.isalnum() else "-" for c in self.data["rig"]["name"])
        dest = ARCHIVE_DIR / f"{stamp}-{safe}.json"
        self.data["ended_at"] = _now()
        self._save()
        self.path.replace(dest)
        self.data = None
        return dest

    def _record(self, label: str, kind: str, before: dict, after: dict) -> None:
        d = self._require()
        d["steps"].append(
            {
                "at": _now(),
                "label": label,
                "kind": kind,
                "before": before,
                "after": after,
            }
        )
        self._save()

    # ------------------------------------------------------------------ writing
    def _converge(self, target: dict, settle: float = 0.15) -> None:
        """Make the loaded rig equal `target` with as few writes as possible."""
        current = self.read()
        metas = self.metas(target, current)
        same_chain = chain_ids(target["chain"]) == chain_ids(current["chain"]) and (
            target["chain"].get("Routing") == current["chain"].get("Routing")
        )
        if not same_chain:
            apply_entry(self.hr, target, metas, settle)
            return
        for name, vals in block_changes(target, current, metas).items():
            write_block(self.hr, name, vals, metas[name], settle)

    def tweak(self, block: str, settings: dict, confirm: Confirm) -> dict:
        """Set real-unit values on a block in the chain."""
        rigs, drift = self._prepare()
        before = self.read()
        in_chain = [b["block"] for b in before["blocks"]]
        from .knowledge import resolve

        try:
            block = resolve(block, in_chain)
        except KeyError as e:
            raise SessionError(
                f"{block!r} is not in the loaded chain ({', '.join(in_chain)}). "
                "Writing to it would have no audible effect."
            ) from e
        meta = self.meta(block)
        props = meta.get("properties", {})
        raw, errors = self.encode(settings, props)
        if errors:
            raise SessionError(f"{block}: " + "; ".join(errors))
        cur = next(b["params"] for b in before["blocks"] if b["block"] == block)
        plan = [f"{block} on {rigs.get('loadedName')!r}:"]
        for k, v in raw.items():
            plan.append(
                f"  {k}: {fmt_value(cur.get(k), props.get(k))} -> {fmt_value(v, props.get(k))}"
            )
        if not confirm("\n".join(plan)):
            raise Aborted
        self._begin()
        write_block(self.hr, block, raw, meta)
        after = self.read()
        got = next(b["params"] for b in after["blocks"] if b["block"] == block)
        problems = check_written(block, raw, got, props)
        label = f"tweak {block}: " + ", ".join(f"{k}={v}" for k, v in settings.items())
        self._record(label, "tweak", before, after)
        return {"lines": [], "problems": problems, "drift": drift}

    def try_recipe(self, name: str, confirm: Confirm) -> dict:
        # confirm() returning False (as a dry run does) leaves the pedal and session untouched
        """Replace the chain with a recipe's blocks (serial, in order), each reset to its
        defaults and then set to the recipe settings. Verifies by reading back."""
        from . import knowledge

        recipe = knowledge.load_recipe(name)
        rigs, drift = self._prepare()
        before = self.read()
        types = self.module_types()
        steps = recipe.get("chain", [])
        if len(steps) > SLOTS:
            raise SessionError(
                f"recipe has {len(steps)} blocks, the chain has {SLOTS} slots"
            )
        names = [s["block"] for s in steps]
        if dupes := {n for n in names if names.count(n) > 1}:
            raise SessionError(
                f"block used twice: {', '.join(dupes)} (use the second instance, e.g. 'Amp 2')"
            )
        targets, errors = [], []
        for slot, step in enumerate(steps, 1):
            block = step["block"]
            if block not in types:
                errors.append(f"{block}: unknown block type")
                continue
            meta = self.meta(block)
            props = meta.get("properties", {})
            raw, errs = self.encode(step.get("settings") or {}, props)
            errors += [f"{block}.{e}" for e in errs]
            params = defaults(props, raw)
            params.update(raw)
            targets.append(
                {"slot": slot, "block": block, "params": params, "settings": raw}
            )
        if errors:
            raise SessionError(
                "recipe doesn't fit the block schemas:\n  " + "\n  ".join(errors)
            )

        chain = dict(before["chain"])
        for i in range(1, SLOTS + 1):
            chain[f"ModuleType{i}"] = 0
        for t in targets:
            chain[f"ModuleType{t['slot']}"] = types.index(t["block"])
        chain["Routing"] = 0  # serial
        target = {
            "rig": before["rig"],
            "chain": chain,
            "blocks": [
                {"slot": t["slot"], "block": t["block"], "params": t["params"]}
                for t in targets
            ],
        }

        settings_lines = []
        for t in targets:
            props = self.meta(t["block"]).get("properties", {})
            vals = ", ".join(
                f"{k}={fmt_value(v, props.get(k))}" for k, v in t["settings"].items()
            )
            settings_lines.append(
                f"    {t['slot']:>2} {t['block']}: {vals or '(defaults)'}"
            )
        old = " > ".join(b["block"] for b in before["blocks"]) or "(empty)"
        plan = [
            f"Try recipe {recipe['name']!r} on the loaded rig {rigs.get('loadedName')!r}"
            + (" (has unsaved edits)" if rigs.get("dirty") else ""),
            f"  chain now: {old}",
            f"  chain new: {' > '.join(names)}  (serial; every block reset to defaults first)",
            *settings_lines,
            "  The rig will show as edited on the pedal. Nothing is saved; "
            + "`headrush restore` puts it back.",
        ]
        if not confirm("\n".join(plan)):
            raise Aborted
        self._begin()

        self._converge(target)
        after = self.read()
        metas = self.metas(target, after)
        got = {b["block"]: b["params"] for b in after["blocks"]}
        problems = [
            line
            for t in targets
            for line in check_written(
                t["block"],
                t["settings"],
                got.get(t["block"], {}),
                metas[t["block"]].get("properties", {}),
            )
        ]
        others = [x for x in diff_states(target, after, metas) if x not in problems]
        tempo = bpm(after["rig"])
        lines = [
            f"{b['slot']:>2} {b['block']}: "
            + ", ".join(summarise_block(b, metas.get(b["block"], {}), tempo))
            for b in after["blocks"]
        ]
        self._record(f"try {recipe['name']}", "try", before, after)
        return {
            "plan": plan,
            "lines": lines,
            "problems": problems,
            "others": others,
            "drift": drift,
        }

    def undo(self, confirm: Confirm, force: bool = False) -> dict:
        d = self._require()
        if not d["steps"]:
            raise SessionError("nothing to undo")
        self.check_rig()
        step = d["steps"][-1]
        current = self.read()
        drift = diff_states(step["after"], current, self.metas(step["after"], current))
        if drift and not force:
            raise SessionError(
                "the pedal changed since that step (edits on the pedal would be lost):\n  "
                + "\n  ".join(drift[:12])
                + "\nRe-run with --force to undo anyway."
            )
        if not confirm(f"Undo: {step['label']}"):
            raise Aborted
        self._converge(step["before"])
        after = self.read()
        problems = diff_states(step["before"], after, self.metas(step["before"], after))
        d["steps"].pop()
        self._save()
        return {"label": step["label"], "problems": problems}

    def restore(
        self, confirm: Confirm, reload: bool | None = None, force: bool = False
    ) -> dict:
        """Back to the snapshot. When the snapshot had no unsaved edits, the default is to
        reload the rig from the pedal's memory, which also restores footswitch and pedal
        assignments that a rebuild can't. Otherwise the snapshot is rebuilt."""
        d = self._require()
        self.check_rig()
        current = self.read()
        drift = self.drift(current)
        if drift and not force:
            raise SessionError(
                "the pedal changed since the last step (edits on the pedal would be lost):\n  "
                + "\n  ".join(drift[:12])
                + "\nRe-run with --force to restore anyway."
            )
        snap_dirty = d["rig"]["dirty"]
        if reload is None:
            reload = not snap_dirty
        if reload and snap_dirty:
            raise SessionError(
                "the snapshot had unsaved edits; reloading would lose them. Use rebuild."
            )
        how = (
            f"reload {d['rig']['name']!r} from the pedal's memory (discards the experiment)"
            if reload
            else f"rebuild the snapshot of {d['rig']['name']!r} taken {d['started_at']}"
        )
        if not confirm(f"Restore: {how}"):
            raise Aborted
        if reload:
            # A dirty rig makes loadRigConfirm open the save/discard dialog on the
            # touchscreen (2026-12-21); restore means discard, so answer it here.
            self.hr.call(RIGS, "loadRigConfirm", d["rig"]["id"], d["rig"]["sr_id"])
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                time.sleep(0.3)
                if self.hr.props(SAVE_DIALOG).get("displayDialog"):
                    self.hr.call(SAVE_DIALOG, "discard")
                    continue
                r = self.hr.props(RIGS)
                if r.get("loadedID") == d["rig"]["id"] and not r.get("dirty"):
                    break
            time.sleep(0.5)
        else:
            self._converge(d["snapshot"])
        after = self.read()
        problems = diff_states(d["snapshot"], after, self.metas(d["snapshot"], after))
        dirty = self.hr.props(RIGS).get("dirty")
        if not problems:
            d["steps"] = []
            self._save()
        return {"how": how, "problems": problems, "dirty": dirty}

    def save_as(self, name: str, confirm: Confirm) -> dict:
        """Save the loaded rig as a NEW rig. Refuses any name already in use."""
        name = name.strip()
        if not name:
            raise SessionError("empty name")
        rigs = self.hr.props(RIGS)
        taken = {n.strip().casefold() for n in rigs.get("AllRigNames", [])}
        if name.casefold() in taken:
            raise SessionError(f"a rig named {name!r} already exists; pick a new name")
        if not self.hr.call(RIGS, "canSaveNewRig"):
            raise SessionError("the pedal says it can't save a new rig (full?)")
        setlist = self.hr.props(SETLISTS).get("loadedName")
        also = (
            f"\n  The pedal has setlist {setlist!r} loaded: the new rig is appended to it too."
            if setlist
            else ""
        )
        if not confirm(
            f"Save the loaded rig ({rigs.get('loadedName')!r} with this session's changes)"
            f" as a NEW rig {name!r}{also}"
        ):
            raise Aborted
        ok = self.hr.call(RIGS, "saveRigAs", name, -1)
        time.sleep(1)
        after = self.hr.props(RIGS)
        return {
            "ok": ok,
            "loaded": after.get("loadedName"),
            "dirty": after.get("dirty"),
        }


def check_written(block: str, raw: dict, got: dict, props: dict) -> list[str]:
    """Values that didn't read back as written."""
    return [
        f"{block}.{k}: want {fmt_value(v, props.get(k))} got {fmt_value(got.get(k), props.get(k))}"
        for k, v in raw.items()
        if not same_value(v, got.get(k), props.get(k))
    ]


def defaults(props: dict, raw: dict) -> dict:
    """Schema defaults for every writable number/boolean, with `On` = True. The free
    time/rate of a param that `raw` turns synced is left out (the pedal ignores it)."""
    skip = {
        free
        for free, (_, flag) in synced_pairs(props).items()
        if flag and raw.get(flag)
    }
    out = {}
    for k, s in props.items():
        xo = s.get("x-options") or {}
        if s.get("readOnly") or k in skip or "default" not in xo:
            continue
        if s.get("type") in ("number", "boolean"):
            out[k] = xo["default"]
    if "On" in props:
        out["On"] = True
    return out


__all__ = ["Aborted", "Session", "SessionError", "defaults"]
