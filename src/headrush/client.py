"""Client for the HeadRush "Remote Editor" API (reverse-engineered from the web UI bundle).

Transport:
  REST  http://<host>/api/v1/...
    GET  /subtree[/path]                 -> whole object tree {path: {meta, value}}
    GET  /object-properties/<path>       -> current property values of one object
    PUT  /object-properties/<path>       -> set properties  (JSON body {prop: value})
    GET  /object-meta/<path>             -> property schema (types, min/max, algo...)
    POST /object-method/<path>/<method>  -> {"arguments": [...]} -> {"methodReturnValue": ...}
  WS   ws://<host>/  -> JSON notifications: objectAdded, objectRemoved,
                        objectPropertyAdded, objectPropertyRemoved, propertyValueChanged,
                        webAccessChanged
  Auth: cookie `sessionID`. Unpaired requests return 401 {"pairState": "notPaired"}.
        POST /api/auth -> {"pairState": "pending", "pairPin": "...."}; accept on the device.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

DEFAULT_HOST = "headrushflexprime.local."
SESSION_FILE = Path.home() / ".config" / "headrush" / "session.json"


class NotPaired(Exception):
    def __init__(self, info: dict):
        super().__init__(f"Not paired: {info}")
        self.info = info


class HeadRush:
    def __init__(self, host: str = DEFAULT_HOST, session_file: Path = SESSION_FILE):
        self.host = host
        self.session_file = session_file
        self.http = httpx.Client(base_url=f"http://{host}", timeout=15)
        # We manage the session cookie ourselves: httpx's jar ends up with duplicate
        # `sessionID` entries (different domains) and raises CookieConflict.
        self._sid: str | None = None
        self._load_session()

    # --- session persistence -------------------------------------------------
    def _load_session(self) -> None:
        if self.session_file.exists():
            data = json.loads(self.session_file.read_text())
            self._sid = data.get(self.host)

    def _save_session(self) -> None:
        sid = self._sid
        if not sid:
            return
        self.session_file.parent.mkdir(parents=True, exist_ok=True)
        data = (
            json.loads(self.session_file.read_text())
            if self.session_file.exists()
            else {}
        )
        data[self.host] = sid
        self.session_file.write_text(json.dumps(data, indent=2))
        self.session_file.chmod(0o600)

    @property
    def session_id(self) -> str | None:
        return self._sid

    # --- low level -----------------------------------------------------------
    def _raw(self, method: str, url: str, **kw) -> httpx.Response:
        headers = kw.pop("headers", {})
        if self._sid:
            headers["Cookie"] = f"sessionID={self._sid}"
        r = self.http.request(method, url, headers=headers, **kw)
        self.http.cookies.clear()
        if (new_sid := r.cookies.get("sessionID")) and new_sid != self._sid:
            self._sid = new_sid
            self._save_session()
        return r

    def _req(self, method: str, url: str, **kw) -> Any:
        r = self._raw(method, url, **kw)
        body = r.json() if r.content else None
        if r.status_code == 401:
            raise NotPaired(body or {})
        r.raise_for_status()
        return body

    def subtree(self, path: str = "") -> dict:
        return self._req("GET", f"/api/v1/subtree{path}")

    def props(self, path: str) -> dict:
        return self._req("GET", f"/api/v1/object-properties{path}")

    def meta(self, path: str) -> dict:
        return self._req("GET", f"/api/v1/object-meta{path}")

    def set_props(self, path: str, values: dict) -> Any:
        return self._req("PUT", f"/api/v1/object-properties{path}", json=values)

    def call(self, path: str, method: str, *args: Any) -> Any:
        res = self._req(
            "POST",
            f"/api/v1/object-method{path}/{method}",
            json={"arguments": list(args)},
        )
        return res.get("methodReturnValue") if isinstance(res, dict) else res

    # --- pairing -------------------------------------------------------------
    def status(self) -> dict:
        """Return {'paired': True} or the device's pair info."""
        try:
            self.props("/Evil/Engine/Patch/Rig")
            return {"paired": True}
        except NotPaired as e:
            return {"paired": False, **e.info}

    def pair(self, timeout: float = 120, on_pin=print) -> bool:
        st = self.status()
        if st.get("paired"):
            return True
        if st.get("pairState") != "pending":
            st = self._raw("POST", "/api/auth", json={}).json()
        if st.get("pairError"):
            raise RuntimeError(f"Pairing refused: {st}")
        on_pin(
            f"PIN shown on device: {st.get('pairPin', '?')} -> accept it on the HeadRush"
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(2)
            st = self.status()
            if st.get("paired"):
                return True
            if st.get("pairError") in ("denied", "blocked"):
                raise RuntimeError(f"Pairing {st['pairError']}")
        return False

    # --- convenience ---------------------------------------------------------
    def rig(self) -> dict:
        return self.props("/Evil/Engine/Patch/Rig")

    def chain(self) -> dict:
        return self.props("/Evil/Engine/Patch/Chain")

    def ws_url(self) -> str:
        return f"ws://{self.host}"
