# Contract: `jobhunter board` CLI Command

Launches the local triage/tracker board (see [http.md](./http.md)). Consistent with
the existing `jobhunter <verb>` surface (`init`, `discover`, `score`, `run`). The
board is **user-launched and manual** — it neither schedules nor runs the pipeline.

## Usage

```text
jobhunter board [--host HOST] [--port PORT]
```

| Flag | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | Interface to bind. Localhost by default (no data leaves the machine). Pass a LAN address (e.g. `0.0.0.0`) to reach the board from a phone on the same network — an explicit privacy trade-off (FR-016). |
| `--port` | `8000` | TCP port to serve on. |

## Behaviour

### C-CLI1 — Launch
`board` starts uvicorn serving the FastAPI app (from the `web/app.py` factory) on the
given host/port and blocks until interrupted (Ctrl-C). It prints the URL it is
serving on so the user can open it on their phone/desktop.

### C-CLI2 — Preconditions
The board reads the existing store. If the store does not exist yet (`init` never
run), the command MUST fail fast with a clear, actionable message (mirroring how
`discover`/`score` handle a missing store) and a non-zero exit code — it MUST NOT
create or migrate the store implicitly.

### C-CLI3 — Manual-only / no pipeline work
`board` MUST NOT trigger discovery, scoring, LLM, or any external network call, and
MUST NOT start a scheduler (Constitution: manual trigger only; FR-014). It only
serves reads of, and validated state writes to, the existing store.

### C-CLI4 — Observability
Startup and shutdown are logged via `obs` under a correlation id; per-action tracing
happens in the HTTP layer (see [http.md](./http.md) C-H4). A fatal startup error
(e.g. port in use, missing store) exits non-zero with a clear message and is surfaced
consistently with the other commands' error handling.

## Exit codes

| Code | Condition |
|---|---|
| 0 | Clean shutdown (user interrupt after a normal serve) |
| non-zero | Missing store (C-CLI2), bind failure (port in use / bad host), or other fatal startup error |

## Test expectations

- `board` with a missing store exits non-zero with an actionable message and starts
  no server (mirrors `test_cli_score.py` precondition tests).
- Argument parsing: `--host`/`--port` are parsed and passed to the server launch
  (verified without actually binding — the uvicorn run is patched in the unit test).
- The command wiring does not import or invoke any discovery/scoring/LLM code path
  (manual-only guarantee, C-CLI3).
