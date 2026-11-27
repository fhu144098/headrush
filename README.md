# headrush

Lightweight Python client and CLI for the HeadRush Flex Prime "Remote Editor" web API
(`http://headrushflexprime.local./`). Reverse-engineered from the web UI's JS bundle.

## Setup
```sh
uv sync
uv run headrush status
uv run headrush pair        # a PIN appears; accept it on the device
```
The session cookie is stored in `~/.config/headrush/session.json`.

## Commands
```sh
uv run headrush rig                              # current rig
uv run headrush tree --paths                     # list every object path
uv run headrush get  /Evil/Engine/Patch/Chain
uv run headrush meta /Evil/Engine/Tempo          # property schema
uv run headrush set  /Evil/Engine/Patch/Env_Filter On=true   # values are normalised 0..1; check `meta` first
uv run headrush call /Evil/API/Setlists getSetlist <setlist-id>
uv run headrush watch                            # live change notifications (WebSocket)
uv run headrush scan                             # load every rig, write data/catalogue.json + data/rigs.md
```
`scan` switches through every rig on the pedal (turn the volume down) and restores the original at the end.
See [CLAUDE.md](CLAUDE.md) for API details and safety rules, and [docs/plan.md](docs/plan.md) for the roadmap.

## API summary
| Verb | Path | Purpose |
|---|---|---|
| GET | `/api/v1/subtree[/path]` | object tree `{path: {meta, value}}` |
| GET/PUT | `/api/v1/object-properties/<path>` | read / write property values |
| GET | `/api/v1/object-meta/<path>` | property schema |
| POST | `/api/v1/object-method/<path>/<method>` | body `{"arguments": [...]}` |
| POST | `/api/auth` | start pairing → `{pairState, pairPin}` |
| WS | `ws://<host>/` | `propertyValueChanged`, `objectAdded`, … |

Known object paths: `/Evil/Engine/Patch/{Rig,Chain,Mix,CurrentBlock}`, `/Evil/Engine/{Tempo,Tuner,FootSwitch,Pedal,DrumsCtrl,…}`,
`/Evil/API/{Rigs,Setlists,Blocks,RigSaveDialog}`.

Known methods (from the bundle): `Rigs.loadRigConfirm(a,b)`, `Rigs.renameRig(a,b)`, `Rigs.saveRig()`,
`Setlists.loadSetlist(a,b)`, `Blocks.categoryBlocks(a,b)`, `Blocks.serializeBlock(a,b)`, `DrumsCtrl.togglePlay()`, …
