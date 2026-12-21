"""Tiny CLI for exploring the HeadRush Remote Editor API."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .audio import AudioError
from .client import DEFAULT_HOST, HeadRush, NotPaired
from .session import Aborted, SessionError

__all__ = ["HeadRush", "main"]


def _dump(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


async def _watch(hr: HeadRush, filt: str | None) -> None:
    import websockets

    headers = {"Cookie": f"sessionID={hr.session_id}"}
    async with websockets.connect(
        hr.ws_url(), additional_headers=headers, origin=f"http://{hr.host}"
    ) as ws:
        print(f"connected to {hr.ws_url()} (Ctrl-C to stop)", file=sys.stderr)
        async for msg in ws:
            if filt and filt not in msg:
                continue
            print(msg, flush=True)


def _confirm(yes: bool, dry_run: bool = False):
    def ask(plan: str) -> bool:
        print(plan)
        if dry_run:
            print("(dry run: nothing changed)")
            return False
        if yes:
            return True
        if not sys.stdin.isatty():
            print("Not a terminal: re-run with --yes to apply.")
            return False
        return input("Apply on the pedal? [y/N] ").strip().lower() in ("y", "yes")

    return ask


def _report(res: dict) -> None:
    if res.get("drift"):
        print("Note: the pedal changed outside this session since the last step:")
        print("  " + "\n  ".join(res["drift"][:12]))
    for line in res.get("lines", []):
        print(line)
    if res.get("problems"):
        print("VERIFY FAILED:")
        print("  " + "\n  ".join(res["problems"]))
    elif "problems" in res:
        print("Verified: the pedal reads back what was written.")
    if res.get("others"):
        print(f"Other differences from the target ({len(res['others'])}):")
        print("  " + "\n  ".join(res["others"][:20]))


def _confirm_play(yes: bool, what: str) -> bool:
    print(what)
    if yes:
        return True
    if not sys.stdin.isatty():
        print("Not a terminal: re-run with --yes to play.")
        return False
    return input("Play into the pedal? [y/N] ").strip().lower() in ("y", "yes")


def _report_audio(res: dict) -> None:
    for line in res.get("warnings", []):
        print(f"Note: {line}")
    if res.get("leak"):
        print(f"Warning: {res['leak']}")
    if res.get("problems"):
        print("NOT CLEAN:")
        print("  " + "\n  ".join(res["problems"]))
    else:
        print("Clean: no clipping, no dropouts.")


def _show_session(s) -> None:
    if not s.active:
        print("no session (start one with `headrush snapshot`, or `try` starts one)")
        return
    d = s.data
    dirty = " (had unsaved edits)" if d["rig"]["dirty"] else ""
    print(f"Session on {d['rig']['name']!r}{dirty}, started {d['started_at']}")
    blocks = " > ".join(b["block"] for b in d["snapshot"]["blocks"])
    print(f"  snapshot chain: {blocks}")
    for i, st in enumerate(d["steps"], 1):
        print(f"  {i}. {st['at']}  {st['label']}")
    if not d["steps"]:
        print("  (no changes yet)")


def _pedal_files(hr: HeadRush, recipe: str):
    """A PedalFiles when the recipe names a file and the pedal answers, else None."""
    import httpx

    from . import knowledge
    from .files import PedalFiles

    if not knowledge.recipe_files(
        knowledge.load_recipe(recipe), knowledge.load_block_meta()
    ):
        return None
    try:
        hr.status()
    except httpx.HTTPError:
        return None
    return PedalFiles(hr)


def _show_search(res: dict) -> None:
    print(f"{res['total']} tones, page {res['page']}/{res['total_pages']}")
    for t in res["tones"]:
        makes = ", ".join([m for m in t["makes"] if m][:2])
        print(f"\ntone {t['id']}  {t['title']}")
        print(f"  {t['gear']}  {makes}  by {t['author']}  {t['downloads']} downloads")
        print(f"  {t['url']}")
        for arch, models in t["models"].items():
            for m in models:
                print(f"    {arch} model {m['id']}: {m.get('name', '')}")
        if not t["models"]:
            print("    (no NAM A1/A2 model)")
    print("\nDownload one: headrush capture get <model id> [--name NAME]")


def main() -> None:
    p = argparse.ArgumentParser(prog="headrush")
    p.add_argument("--host", default=DEFAULT_HOST)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="check pairing state")
    sub.add_parser("pair", help="pair with the device (accept PIN on the unit)")
    sub.add_parser("rig", help="current rig properties")
    s = sub.add_parser("tree", help="dump object tree (or list paths with --paths)")
    s.add_argument("path", nargs="?", default="")
    s.add_argument("--paths", action="store_true")
    s = sub.add_parser("get", help="object properties")
    s.add_argument("path")
    s = sub.add_parser("meta", help="object property schema")
    s.add_argument("path")
    s = sub.add_parser("set", help="set properties: set /Evil/X key=jsonvalue ...")
    s.add_argument("path")
    s.add_argument("kv", nargs="+")
    s = sub.add_parser(
        "call", help="call method: call /Evil/API/Rigs saveRig [jsonargs...]"
    )
    s.add_argument("path")
    s.add_argument("method")
    s.add_argument("args", nargs="*")
    s = sub.add_parser("watch", help="stream websocket notifications")
    s.add_argument("--filter")
    s = sub.add_parser("scan", help="load every rig and build a local JSON catalogue")
    s.add_argument("-o", "--out", default="data/catalogue.json")
    s = sub.add_parser("block", help="block reference (knowledge/blocks.yaml) + schema")
    s.add_argument("name", nargs="?", help="block name; omit to list all")
    s.add_argument("--all", action="store_true", help="include slot EQ/colour params")
    s.add_argument("--models", action="store_true", help="list the model table")
    s = sub.add_parser("recipe", help="show a style recipe (knowledge/recipes)")
    s.add_argument("name", nargs="?", help="recipe name; omit to list all")
    s = sub.add_parser("rate", help="rate the loaded rig 1-5 and log a snapshot")
    s.add_argument("score", type=int, choices=range(1, 6), metavar="SCORE")
    s.add_argument("-n", "--notes", default="")
    s.add_argument("-t", "--tag", action="append", default=[], help="repeatable")
    s.add_argument("-r", "--recipe", help="recipe this tone was built from")
    s = sub.add_parser("snapshot", help="start a session: snapshot the loaded rig")
    s = sub.add_parser("session", help="show the session (or close it with --end)")
    s.add_argument("--end", action="store_true", help="close and archive the session")
    s = sub.add_parser(
        "tweak", help='set real units: tweak "Gray Comp" Sustain="60 %%"'
    )
    s.add_argument("block")
    s.add_argument("kv", nargs="+", metavar="PARAM=VALUE")
    s.add_argument(
        "-y", "--yes", action="store_true", help="don't ask for confirmation"
    )
    s = sub.add_parser("try", help="apply a recipe onto the loaded rig and verify it")
    s.add_argument("name")
    s.add_argument(
        "-y", "--yes", action="store_true", help="don't ask for confirmation"
    )
    s.add_argument(
        "--dry-run", action="store_true", help="show the plan, change nothing"
    )
    s = sub.add_parser("undo", help="revert the last session step")
    s.add_argument("-y", "--yes", action="store_true")
    s.add_argument("--force", action="store_true", help="even if the pedal changed")
    s = sub.add_parser("restore", help="back to the session snapshot")
    s.add_argument("-y", "--yes", action="store_true")
    s.add_argument("--force", action="store_true", help="even if the pedal changed")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--reload", action="store_true", help="reload the rig from memory")
    g.add_argument(
        "--rebuild", action="store_true", help="rebuild it from the snapshot"
    )
    s = sub.add_parser(
        "save-as", help="save the loaded rig as a NEW rig (name must be free)"
    )
    s.add_argument("name")
    s.add_argument("-y", "--yes", action="store_true")
    s = sub.add_parser("files", help="list NAM captures or IRs on the pedal")
    s.add_argument("kind", choices=["nam", "ir"])
    s.add_argument("filter", nargs="?", help="only names containing this (any case)")
    s = sub.add_parser("capture", help="TONE3000 captures: search, get")
    csub = s.add_subparsers(dest="action", required=True)
    c = csub.add_parser("search", help="search tones, with their A1/A2 models")
    c.add_argument("words", nargs="+")
    c.add_argument("--page", type=int, default=1)
    c.add_argument("-n", type=int, default=10, help="tones per page")
    c = csub.add_parser("get", help="download a model (id from search) to the pedal")
    c.add_argument("model_id", type=int)
    c.add_argument("--name", help="file name on the pedal (default: the model's name)")
    c.add_argument("-y", "--yes", action="store_true")
    s = sub.add_parser("setlist", help="setlists; new/add only touch our own")
    csub = s.add_subparsers(dest="action")
    c = csub.add_parser("new", help="create a NEW, empty setlist (name must be free)")
    c.add_argument("name")
    c.add_argument("-y", "--yes", action="store_true")
    c = csub.add_parser("add", help="append a rig to a setlist this tool created")
    c.add_argument("rig")
    c.add_argument("--to", help="setlist name (needed when we made several)")
    c.add_argument("-y", "--yes", action="store_true")
    s = sub.add_parser("card", help="write/refresh the tone card of the loaded rig")
    s.add_argument("guitar", help="e.g. jazzmaster (folder under knowledge/tones/)")
    s.add_argument("-w", "--words", help="the 'In my words' text")
    s = sub.add_parser(
        "refs", help="reference sounds per guitar (references/<guitar>/)"
    )
    s.add_argument("guitar", nargs="?", help="e.g. jazzmaster; omit to list guitars")
    s = sub.add_parser("log", help="show the rating log")
    s.add_argument("-n", type=int, default=20, help="last N entries")
    s.add_argument("-v", "--verbose", action="store_true", help="show block settings")
    s = sub.add_parser(
        "record", help="record a live take (or reamp a dry track with --reamp)"
    )
    s.add_argument("--seconds", type=float, default=10.0)
    s.add_argument("--out", required=True, type=Path, help="take folder")
    s.add_argument(
        "--reamp", type=Path, metavar="DRY_WAV", help="play this into the rig"
    )
    s.add_argument("-y", "--yes", action="store_true", help="don't ask before playing")
    s = sub.add_parser(
        "latency",
        help="check the USB round-trip delay (Reamp mode): clicks, per-click delays",
    )
    s.add_argument("--clicks", type=int, default=10)
    s.add_argument(
        "--keep", type=Path, help="also write the raw capture to this folder"
    )
    s.add_argument("-y", "--yes", action="store_true", help="don't ask before playing")
    a = p.parse_args()

    hr = HeadRush(a.host)

    def parse(v: str):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return v

    try:
        match a.cmd:
            case "status":
                _dump(hr.status())
            case "pair":
                print("paired" if hr.pair() else "timed out")
            case "rig":
                _dump(hr.rig())
            case "tree":
                t = hr.subtree(a.path)
                if a.paths:
                    print("\n".join(sorted(t)))
                else:
                    _dump(t)
            case "get":
                _dump(hr.props(a.path))
            case "meta":
                _dump(hr.meta(a.path))
            case "set":
                vals = dict(kv.split("=", 1) for kv in a.kv)
                _dump(hr.set_props(a.path, {k: parse(v) for k, v in vals.items()}))
            case "call":
                _dump(hr.call(a.path, a.method, *map(parse, a.args)))
            case "watch":
                asyncio.run(_watch(hr, a.filter))
            case "scan":
                from .catalogue import scan

                scan(hr, Path(a.out))
            case "block":
                from . import knowledge

                if a.name is None:
                    blocks = knowledge.load_blocks()["blocks"]
                    for name, e in blocks.items():
                        what = e.get("role") or f"same as {e.get('same_as')}"
                        print(f"{name:<22} {what}")
                elif a.models:
                    print(knowledge.format_models(a.name))
                else:
                    print(knowledge.format_block(a.name, a.all))
            case "recipe":
                from . import knowledge

                if a.name is None:
                    for name in knowledge.recipe_names():
                        print(
                            f"{name:<18} {knowledge.load_recipe(name).get('title', '')}"
                        )
                else:
                    print(knowledge.format_recipe(a.name, _pedal_files(hr, a.name)))
            case "files":
                from . import files

                start, ftype = files.KINDS[a.kind]
                found = files.list_files(hr, start, ftype)
                if a.filter:
                    found = [f for f in found if a.filter.casefold() in f.casefold()]
                print("\n".join(found) or "(none)")
            case "capture":
                from . import files

                if a.action == "search":
                    _show_search(files.search(hr, " ".join(a.words), a.page, a.n))
                else:
                    path = files.get(hr, a.model_id, _confirm(a.yes), a.name)
                    print(f"on the pedal: {path}")
                    print(
                        f'Load it: headrush tweak "Neural Amp Modeler" "LoadedClone={path}"'
                    )
            case "setlist":
                from . import setlists

                if a.action == "new":
                    res = setlists.new(hr, a.name, _confirm(a.yes))
                    print(
                        f"created {res['name']!r} ({res['id']}); loaded setlist now:"
                        f" {res['loaded'] or 'All Rigs'}"
                    )
                elif a.action == "add":
                    res = setlists.add(hr, a.rig, _confirm(a.yes), a.to)
                    print(f"{res['setlist']}: {', '.join(res['rigs'])}")
                    print(f"old setlist saved to {res['backup']}")
                    _report({"problems": res["problems"]})
                else:
                    for r in setlists.listing(hr):
                        mark = ("*" if r["loaded"] else " ") + (
                            "ours" if r["ours"] else "    "
                        )
                        print(f"{mark} {r['name']:<24} {r['count']:>3} rigs")
            case "refs":
                from . import references

                if a.guitar is None:
                    for g in references.guitars():
                        print(f"{g:<16} {len(references.listing(g))} sounds")
                else:
                    for r in references.listing(a.guitar):
                        extra = ", ".join(
                            x
                            for x in (
                                r["bpm"] and f"{r['bpm']} bpm",
                                r["key"],
                                r["seconds"] and f"{r['seconds']} s",
                            )
                            if x
                        )
                        print(f"{r['name']:<32} {extra:<28} {r['file']}")
                        if r["notes"]:
                            print(f"    {r['notes']}")
            case "card":
                from . import cards, knowledge
                from .catalogue import BLOCKS, RIGS, read_loaded_rig
                from .session import Session

                rigs = hr.props(RIGS)
                snapshot = read_loaded_rig(hr, hr.props(BLOCKS)["ModuleTypes"])
                s = Session(hr)
                meta = {**knowledge.load_block_meta(), **s.metas(snapshot)}
                path, new = cards.write_card(a.guitar, rigs, snapshot, meta, a.words)
                print(f"{'wrote' if new else 'refreshed the chain in'} {path}")
                if rigs.get("dirty"):
                    print(
                        "Note: the rig has unsaved edits; save it before relying on this card."
                    )
            case "rate":
                from . import knowledge
                from .catalogue import BLOCKS, RIGS, read_loaded_rig

                rigs = hr.props(RIGS)
                snapshot = read_loaded_rig(hr, hr.props(BLOCKS)["ModuleTypes"])
                if a.recipe:
                    a.recipe = knowledge.resolve(a.recipe, knowledge.recipe_names())
                entry = knowledge.make_rating(
                    snapshot,
                    rigs,
                    a.score,
                    a.notes,
                    a.tag,
                    a.recipe,
                    knowledge.load_block_meta(),
                )
                knowledge.append_log(entry)
                print(knowledge.format_log([entry], verbose=True))
                print(f"logged to {knowledge.LOG_FILE}")
            case "snapshot":
                from .session import Session

                s = Session(hr)
                s.start()
                _show_session(s)
                print(f"saved to {s.path}")
            case "session":
                from .session import Session

                s = Session(hr)
                if a.end:
                    dest = s.end()
                    print(
                        f"session closed, archived to {dest}" if dest else "no session"
                    )
                else:
                    _show_session(s)
            case "tweak":
                from .session import Session

                settings = dict(kv.split("=", 1) for kv in a.kv)
                _report(Session(hr).tweak(a.block, settings, _confirm(a.yes)))
            case "try":
                from .session import Session

                s = Session(hr)
                _report(s.try_recipe(a.name, _confirm(a.yes, a.dry_run)))
                print("Rate it: headrush rate <1-5> -r", a.name, "-n '...'")
                print("Back: headrush undo / headrush restore")
            case "undo":
                from .session import Session

                res = Session(hr).undo(_confirm(a.yes), a.force)
                print(f"undone: {res['label']}")
                _report({"problems": res["problems"]})
            case "restore":
                from .session import Session

                reload = True if a.reload else False if a.rebuild else None
                res = Session(hr).restore(_confirm(a.yes), reload, a.force)
                _report({"problems": res["problems"]})
                if res["dirty"] and not res["problems"]:
                    print(
                        "The pedal still shows the rig as edited (chain changes set that"
                        " flag). The content matches the snapshot."
                    )
                print("Session kept; `headrush session --end` to close it.")
            case "save-as":
                from .session import Session

                res = Session(hr).save_as(a.name, _confirm(a.yes))
                print(f"saveRigAs -> {res['ok']}; loaded now: {res['loaded']!r}")
            case "log":
                from . import knowledge

                print(knowledge.format_log(knowledge.read_log()[-a.n :], a.verbose))
            case "record":
                from . import audio

                if a.reamp:
                    if not _confirm_play(
                        a.yes, f"Reamp: play {a.reamp} on USB out {audio.REAMP_OUT}."
                    ):
                        return
                    res = audio.reamp(a.reamp, a.out)
                else:
                    print(f"Recording {a.seconds:g} s... play now.", flush=True)
                    res = audio.record(a.seconds, a.out)
                info = res["info"]
                print(f"wrote {res['out']}/processed.wav, dry.wav, take.json")
                if "delay_samples" in info:
                    print(
                        f"  round trip this run: {info['delay_samples']} samples"
                        f" = {info['delay_samples'] * 1000 / audio.SR:.2f} ms"
                    )
                print(f"  processed peak {info['processed']['peak_db']} dBFS")
                if "dry" in info:
                    print(f"  dry       peak {info['dry']['peak_db']} dBFS")
                if "lag_vs_original_ms" in info:
                    print(
                        f"  lag vs the original processed.wav: {info['lag_vs_original_ms']} ms"
                    )
                _report_audio(res)
            case "latency":
                from . import audio

                if not _confirm_play(
                    a.yes,
                    f"Play {a.clicks} clicks (-6 dBFS) on USB out {audio.REAMP_OUT}."
                    " Needs Reamp mode on and a clean rig (no gate, delay or reverb).",
                ):
                    return
                res = audio.measure_latency(a.clicks, keep=a.keep)
                lat = res["latency"]
                print(
                    f"round trip: {lat['samples']} samples = {lat['ms']} ms"
                    f" (spread {lat['spread_samples']} samples)"
                )
                print(f"  per click, in 1/2: {lat['per_click']}")
                print(f"  per click, in 3/4: {lat['per_click_dry']}")
                if lat["dry_samples"] is not None:
                    print(
                        f"  the click also comes back on in 3/4: {lat['dry_samples']} samples"
                    )
                print(f"saved to {audio.CONFIG_FILE}" if res["saved"] else "not saved")
                _report_audio(res)
    except AudioError as e:
        sys.exit(str(e))
    except KeyError as e:
        sys.exit(str(e).strip("\"'"))
    except Aborted as e:
        print(e)
    except SessionError as e:
        sys.exit(str(e))
    except NotPaired as e:
        sys.exit(f"Not paired ({e.info}). Run: uv run headrush pair")
    except KeyboardInterrupt:
        pass
