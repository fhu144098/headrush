"""Tiny CLI for exploring the HeadRush Remote Editor API."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .client import DEFAULT_HOST, HeadRush, NotPaired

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
                from pathlib import Path

                from .catalogue import scan

                scan(hr, Path(a.out))
    except NotPaired as e:
        sys.exit(f"Not paired ({e.info}). Run: uv run headrush pair")
    except KeyboardInterrupt:
        pass
