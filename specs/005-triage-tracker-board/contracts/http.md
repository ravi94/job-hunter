# Contract: HTTP Routes (Triage & Tracker Board)

Server-rendered HTML over FastAPI, post/redirect/get (PRG) for transitions. No JSON
API in v1. All routes are served locally (bind default `127.0.0.1`, see
[cli.md](./cli.md)). Handlers are thin wrappers over `web/views.py` (reads) and the
`set_state` store write (see [state_machine.md](./state_machine.md)).

## Routes

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Redirect to `/triage` (default landing) |
| GET | `/triage` | Render the scored inbox (US1) |
| GET | `/tracker` | Render the tracker, grouped by stage + work mode/location (US3) |
| POST | `/jobs/transition` | Apply a triage/tracker transition, then redirect |

### C-H1 — `GET /triage`
Renders one card per job in `state='scored'`, **descending score** (ties by id).
Each card shows the full explanation (score, breakdown, matched skills, optional
re-rank reason) and an apply link when present, plus **Interested** and **Skip**
actions (each a POST form to the transition route). When the inbox is empty, renders
an explicit empty state (FR-012), HTTP 200 — never an error.

### C-H2 — `GET /tracker`
Renders jobs in `state IN ('interested','applied','interviewing')`, grouped by stage
in fixed order Interested → Applied → Interviewing with per-stage counts, and within
each stage grouped by work mode/location (FR-011). Each card shows the same
explanation fields and the next-stage action(s) plus any allowed correction action.
`skipped` jobs never appear. Empty stages/tracker render an explicit empty state
(FR-012), HTTP 200.

### C-H3 — `POST /jobs/transition`
- **Body**: form-encoded `job_id` and `to_state` (the latter one of `interested`,
  `skipped`, `applied`, `interviewing`), plus an `origin` hint for the redirect
  target. Both the job id and the target travel in the body, not the URL path,
  because ids are free-form `title|company|city` text that may contain any
  character (including `/`, which a path parameter cannot carry). One route serves
  every button.
- **On a missing `job_id`**: responds **400**, no read/write.
- **On a legal transition** (per state_machine.md): calls `set_state`, then responds
  **303 See Other** redirecting back to the originating view (`/triage` for triage
  actions, `/tracker` for tracker actions) so a reload re-GETs current truth (PRG,
  FR-017). The transition is traced (job id + from→to, metadata only — FR-018).
- **On an illegal transition** (rejected by `set_state`, C-SS3): responds **400 Bad
  Request** (or **409 Conflict** for a state-changed-underneath case) rendering a
  clear message; **no state change** occurs. The board's other state is unaffected
  (spec edge case "invalid transition").
- **On an unknown `job_id`** (C-SS4): responds **404 Not Found**; nothing is written.
- **On an unknown/malformed `to_state`**: responds **400**, no write.

### C-H4 — Observability (FR-018 / Constitution VIII)
Every POST transition mints/threads a correlation id and emits one trace carrying
**metadata only** — `job_id`, `from`, `to`, outcome, duration — never resume/prefs/
profile/job-description payloads. Logs go to the existing rotating file handler. An
unhandled handler exception routes to `obs.notify_error` and returns **500** with a
generic message (no payload leaked).

### C-H5 — Privacy / binding (FR-016 / SC-007)
The app makes no outbound network call and sends no data to any third party. It binds
to localhost by default; LAN exposure is an explicit user opt-in via the CLI
(`--host`), documented with its trade-off in [cli.md](./cli.md) and quickstart.

## Rendering rules (shared by both views)

- **Explanation always present** (FR-007/009): no card renders a bare score; the
  breakdown and matched skills are always shown. Proxy-derived components are
  labelled **inferred**, not measured.
- **Optional fields degrade cleanly** (spec edge case): a missing re-rank reason or
  apply URL simply omits that element; the rest of the card is intact.
- **Mobile-first**: layout targets a phone viewport first (SC-001); usable on desktop.

## Test expectations (via `fastapi.testclient.TestClient`, fixture store)

- `GET /triage` returns 200 and lists exactly the `scored` jobs in descending-score
  order; a triaged job does not appear.
- `GET /tracker` returns 200 and groups the three tracker stages correctly; `skipped`
  and `scored` jobs do not appear.
- `POST /jobs/transition` with a legal `to_state` → 303 redirect, and a
  subsequent GET reflects the new state (PRG round-trip).
- `POST` with an illegal `to_state` → 400/409, state unchanged in the store.
- `POST` to an unknown job id → 404, nothing written.
- Empty store → both GET views return 200 with an empty state, no error.
