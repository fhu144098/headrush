"""Files on the pedal (NAM captures, IRs) and TONE3000 captures.

`FileAccess.ls(folder, fileType)` lists the files of one type in one folder; fileType 0
lists its subfolders. File params in block schemas carry `x-options.fileType` and
`startPath` (NAM `LoadedClone`: 9, "Neural Amp Modeler"; IR `IR`: 2, "Impulse Responses"),
and their value is the path from the pedal's root, e.g.
"Neural Amp Modeler/Tone 3000/Fortin_TS9_1.nam".

TONE3000 runs on the pedal (`/Evil/API/Tone3000`, signed in on the touchscreen). Each call
takes a JSON string and answers {"success", "errorMessage" | "result"}:
  searchTones({"query", "page", "pageSize"})       -> {"total", "total_pages", "tones": [...]}
  fetchModels({"toneId", "architecture": 1 | 2})   -> [{"id", "name", "url"}]  (NAM A1 / A2)
  downloadModelToDevice(model_id, url, name)        -> writes Neural Amp Modeler/Tone 3000/<name>.nam
Downloading only adds a file: a name already in that folder is refused here.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

from .client import HeadRush
from .session import Aborted, Confirm, SessionError

ROOT = Path(__file__).resolve().parents[2]
CACHE_FILE = ROOT / "data" / "captures.json"  # models seen by `capture search`

FILE_ACCESS = "/Evil/API/FileAccess"
TONE3000 = "/Evil/API/Tone3000"
FOLDERS = 0  # fileType that lists subfolders
KINDS = {"nam": ("Neural Amp Modeler", 9), "ir": ("Impulse Responses", 2)}
T3K_FOLDER = "Neural Amp Modeler/Tone 3000"
NAM_TYPE = 9


class CaptureError(SessionError):
    pass


# --------------------------------------------------------------------------- pedal files


def stem(path: str) -> str:
    """File name without folder and extension."""
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name else name


def list_files(hr: HeadRush, start: str, file_type: int, depth: int = 4) -> list[str]:
    """Every file of `file_type` under `start`, subfolders included, as full paths."""
    out = [f"{start}/{f}" for f in hr.call(FILE_ACCESS, "ls", start, file_type) or []]
    if depth:
        for sub in hr.call(FILE_ACCESS, "ls", start, FOLDERS) or []:
            out += list_files(hr, f"{start}/{sub}", file_type, depth - 1)
    return sorted(out)


def resolve_file(value: str, paths: list[str]) -> str:
    """A full path, or a bare file name (extension optional, any case) -> the full path.
    Raises ValueError when the file isn't on the pedal or the name is ambiguous."""
    v = str(value).strip()
    if v in paths:
        return v
    if "/" in v:  # a path: only an exact (case-insensitive) match
        hits = [p for p in paths if p.casefold() == v.casefold()]
    else:
        key = stem(v).casefold()
        hits = [p for p in paths if stem(p).casefold() == key] or [
            p for p in paths if key in stem(p).casefold()
        ]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise ValueError(f"{v!r} matches several files: {', '.join(hits[:6])}")
    near = difflib.get_close_matches(stem(v), [stem(p) for p in paths], n=5, cutoff=0.4)
    hint = f" Did you mean: {', '.join(near)}?" if near else ""
    raise ValueError(f"{v!r} is not on the pedal.{hint} (`headrush files` lists them)")


class PedalFiles:
    """Resolves file params (captures, IRs) against what is on the pedal, listing each
    folder once."""

    def __init__(self, hr: HeadRush):
        self.hr = hr
        self._paths: dict[tuple[str, int], list[str]] = {}

    def paths(self, start: str, file_type: int) -> list[str]:
        key = (start, file_type)
        if key not in self._paths:
            self._paths[key] = list_files(self.hr, start, file_type)
        return self._paths[key]

    def resolve_settings(self, settings: dict, props: dict) -> tuple[dict, list[str]]:
        """Replace file names in `settings` by full pedal paths. Returns (settings, errors)."""
        out, errors = dict(settings), []
        for param, value in settings.items():
            xo = (props.get(param) or {}).get("x-options") or {}
            if "fileType" not in xo:
                continue
            start = xo.get("startPath") or ""
            try:
                out[param] = resolve_file(value, self.paths(start, xo["fileType"]))
            except ValueError as e:
                errors.append(f"{param}: {e}")
        return out, errors


def file_params(props: dict) -> set[str]:
    return {k for k, s in props.items() if "fileType" in (s.get("x-options") or {})}


# --------------------------------------------------------------------------- TONE3000


def _t3k(hr: HeadRush, method: str, *args):
    reply = hr.call(TONE3000, method, *args)
    data = json.loads(reply) if isinstance(reply, str) and reply else reply
    if not isinstance(data, dict) or not data.get("success"):
        why = data.get("errorMessage") if isinstance(data, dict) else data
        raise CaptureError(f"TONE3000 {method} failed: {why}")
    return data.get("result")


def _require_login(hr: HeadRush) -> None:
    if not hr.props(TONE3000).get("isLoggedIn"):
        raise CaptureError(
            "the pedal is not signed in to TONE3000 (sign in on the touchscreen)"
        )


def _load_cache() -> dict:
    return json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}


def _save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, indent=1, ensure_ascii=False))


def search(hr: HeadRush, query: str, page: int = 1, size: int = 10) -> dict:
    """Search TONE3000 tones and fetch each tone's NAM models (A1/A2). The models are
    remembered in data/captures.json so `capture get <model id>` can download them."""
    _require_login(hr)
    res = _t3k(
        hr, "searchTones", json.dumps({"query": query, "page": page, "pageSize": size})
    )
    cache = _load_cache()
    tones = []
    for t in res.get("tones", []):
        counts = (t.get("a1_models_count"), t.get("a2_models_count"))
        models: dict[str, list] = {}
        for arch, label in ((1, "A1"), (2, "A2")):
            if counts[arch - 1] == 0 and any(counts):
                continue
            got = _t3k(
                hr, "fetchModels", json.dumps({"toneId": t["id"], "architecture": arch})
            )
            if got:
                models[label] = got
            for m in got or []:
                cache[str(m["id"])] = {
                    "id": m["id"],
                    "name": m.get("name", ""),
                    "url": m["url"],
                    "arch": label,
                    "tone_id": t["id"],
                    "tone": t.get("title", ""),
                }
        tones.append(
            {
                "id": t["id"],
                "title": t.get("title", ""),
                "makes": [m.get("name") for m in t.get("makes") or []],
                "gear": t.get("gear", ""),
                "downloads": t.get("downloads_count", 0),
                "favorites": t.get("favorites_count", 0),
                "author": (t.get("user") or {}).get("username", ""),
                "url": t.get("url", ""),
                "tags": [g.get("name") for g in t.get("tags") or []],
                "models": models,
            }
        )
    _save_cache(cache)
    return {
        "total": res.get("total"),
        "page": res.get("page", page),
        "total_pages": res.get("total_pages"),
        "tones": tones,
    }


def safe_name(name: str) -> str:
    """The pedal UI's file-name rule: no <>:"/\\|?*, at most 200 characters."""
    return re.sub(r'[<>:"/\\|?*]', "X", name).strip()[:200]


def get(
    hr: HeadRush,
    model_id: int,
    confirm: Confirm,
    name: str | None = None,
    timeout: float = 120,
) -> str:
    """Download one model (seen by `search`) to Neural Amp Modeler/Tone 3000/. Refuses a
    name already there. Returns the new file's pedal path."""
    model = _load_cache().get(str(model_id))
    if model is None:
        raise CaptureError(
            f"model {model_id} unknown here: run `headrush capture search ...` first"
        )
    _require_login(hr)
    name = safe_name(name or model["name"] or f"model-{model_id}")
    if name.lower().endswith(".nam"):
        name = name[:-4]
    if not name:
        raise CaptureError("empty file name; pass --name")
    existing = hr.call(FILE_ACCESS, "ls", T3K_FOLDER, NAM_TYPE) or []
    if name.casefold() in {stem(f).casefold() for f in existing}:
        raise CaptureError(
            f"{name!r} is already in {T3K_FOLDER}/ on the pedal; pick another with --name"
        )
    if not confirm(
        f"Download {model['arch']} model {model['id']} {model['name']!r}"
        f" (tone {model['tone']!r}) to {T3K_FOLDER}/{name}.nam on the pedal."
        " This only adds a file."
    ):
        raise Aborted
    _t3k(hr, "downloadModelToDevice", int(model["id"]), model["url"], name)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for f in hr.call(FILE_ACCESS, "ls", T3K_FOLDER, NAM_TYPE) or []:
            if stem(f).casefold() == name.casefold():
                return f"{T3K_FOLDER}/{f}"
        time.sleep(1)
    raise CaptureError(
        f"the pedal accepted the download but {name!r} didn't show up in {timeout:g} s"
    )


__all__ = [
    "KINDS",
    "CaptureError",
    "PedalFiles",
    "file_params",
    "get",
    "list_files",
    "resolve_file",
    "search",
]
