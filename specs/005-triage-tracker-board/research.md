# Phase 0 Research: Triage & Tracker Board

All decisions below resolve the "NEEDS CLARIFICATION" candidates implied by the
spec's assumptions. No live-service or benchmark research was required — every
choice is constrained by the constitution (local-first, zero-cost, deterministic
simplicity, single-source-of-truth) and by the existing M1–M4 code.

## D1. Rendering approach — server-rendered HTML, not an SPA

**Decision**: FastAPI serving **server-rendered HTML via Jinja2 templates**, with
the **post/redirect/get (PRG)** pattern for state transitions (a form POST performs
the move, then redirects to a GET that re-renders current truth). No client-side
framework, no JSON API, no build step. Mobile-first styling is a single inline/served
CSS block in `base.html`.

**Rationale**: Single trusted local user, a shortlist in the low hundreds, and
Constitution VI (Deterministic Simplicity / YAGNI). Server-rendered HTML needs no
toolchain, no bundler, and no separate frontend project, and PRG makes "reflect
current persisted truth on reload" (FR-017) the default behaviour rather than
something to engineer. A JSON API + JS SPA would add a build pipeline and a second
source of view state for zero user-visible benefit at this scale.

**Alternatives considered**:
- *JSON API + JS SPA (React/Vue/HTMX-heavy)*: rejected — build step and client state
  management violate YAGNI for one local user; no interaction here needs it.
- *HTMX for partial swaps*: reasonable and compatible, but a full-page PRG reload is
  already sub-second locally (SC-008); adding HTMX now is speculative. Left as an
  easy future enhancement, not v1 scope.
- *Pure CLI triage (no web)*: rejected — the spec's primary form factor is a phone
  (SC-001), which the CLI cannot serve.

## D2. Board states live in the existing `state` column — no schema change

**Decision**: The human-decision lifecycle states — **`interested`, `skipped`,
`applied`, `interviewing`** — are stored in the job's existing `state` column,
alongside the pipeline states already there (`new`, `filtered_out`, `scored`). No new
column, no migration; schema stays at version 2.

**Rationale**: `state` already models the job's lifecycle position and is the single
source of truth the scorer writes (`scored`). Extending its vocabulary keeps all
lifecycle logic in one field and one store, honouring the "single source of truth"
constraint and avoiding a migration. The triage inbox is exactly `state='scored'`;
tracker stages are the three post-Interested states.

**Alternatives considered**:
- *New `triage_state` / `tracker_stage` column(s)*: rejected — splits lifecycle
  across fields, needs a v3 migration, and creates ambiguity (what does `state` mean
  once a separate stage exists?). No benefit for a strictly sequential lifecycle.
- *Separate `applications` table*: rejected — YAGNI; a per-job stage is a single
  enum value, not a relational entity, in v1 (no notes/attachments/history yet).

## D3. Allowed transition graph — forward flow with bounded correction

**Decision**: A single explicit adjacency map defines every legal transition; the
board rejects anything not in it (FR-006), leaving state unchanged. Edges:

- **Triage (from the scored inbox)**: `scored → interested`, `scored → skipped`
- **Tracker (forward)**: `interested → applied`, `applied → interviewing`
- **Correction (bounded, user changed their mind)**:
  - `skipped → interested` (un-skip)
  - `applied → interested`, `interviewing → applied` (step back one stage)

Illegal by construction: any jump that skips a stage (`scored → interviewing`,
`skipped → interviewing`), re-entering triage (`* → scored`, `* → new`), touching
pipeline-owned states (`new`, `filtered_out`), or a no-op self-edge.

**Rationale**: Matches the spec's forward-oriented flow (US1/US3) while allowing the
edge cases the spec calls out (un-skip, step-back) without opening arbitrary
transitions. Keeping it a data-defined graph makes it exhaustively unit-testable
(one test per legal edge, one per representative illegal edge) and keeps
Constitution IV's idempotent-state guarantee auditable. Correction never returns a
job to `scored`, so a decided job can never re-enter the triage inbox (FR-003).

**Alternatives considered**:
- *Forward-only, no corrections*: rejected — the spec's edge cases explicitly want
  mistake recovery, and a purely forward machine would strand a mis-skipped role.
- *Fully unrestricted transitions*: rejected — violates FR-006 and would let the UI
  corrupt lifecycle order (e.g. skip → interviewing).

## D4. Server launch & lifecycle — `jobhunter board` subcommand over uvicorn

**Decision**: Add a `jobhunter board [--host H] [--port P]` CLI subcommand that
launches uvicorn on the FastAPI app. Default bind **`127.0.0.1`** (localhost only);
the user may opt into a LAN bind (e.g. `--host 0.0.0.0`) to reach it from a phone,
which the quickstart documents with its privacy trade-off. `uvicorn` is added as a
dependency; the app object is exposed via an `app.py` factory so it can also be run
directly for tests/dev.

**Rationale**: Keeps the manual-trigger, CLI-launched ethos of the whole tool
(Constitution: no always-on scheduler). Localhost-by-default upholds "no data leaves
the machine" (FR-016) as the safe default; LAN access for the phone form factor is an
explicit, documented opt-in the local user controls. A factory function keeps the
app importable by `TestClient` without starting a server.

**Alternatives considered**:
- *Document `uvicorn jobhunter.web.app:app` only (no subcommand)*: rejected —
  inconsistent with the established `jobhunter <verb>` surface; a subcommand is
  discoverable and lets us default the safe bind.
- *Bind `0.0.0.0` by default*: rejected — exposes the board (and all local job/
  tracking data) to the whole LAN by default, against FR-016's spirit.

## D5. Per-action observability — correlation id per board action

**Decision**: Reuse the existing `obs` infrastructure. On each state-transition
action, mint/thread a correlation id (`obs.new_run_id` / the existing run-id filter)
and emit a trace with **metadata only** — job id and `from→to` state, outcome, and
duration — never resume/prefs/profile/job-description payloads. Logs go to the
existing rotating file handler; unhandled handler errors route to
`obs.notify_error`. Read-only GET renders are logged at a lighter level.

**Rationale**: Satisfies Constitution VIII without new infrastructure — the board
inherits the run-id-threaded rotating logs and ntfy-on-error already used by the
pipeline. Tracing a transition as `{job_id, from, to}` keeps the action auditable
while respecting Principle I (no personal payload in logs). A per-action id (rather
than one id for the whole server process) keeps each user decision isolatable in the
log, mirroring the per-run id model of the CLI.

**Alternatives considered**:
- *One correlation id for the whole server lifetime*: rejected — would blur many
  independent decisions into one id, defeating "isolate one action end to end."
- *A hosted request-tracing service (OpenTelemetry export, etc.)*: rejected —
  Constitution VIII forbids a hosted observability dependency in v1; stdlib logging
  + ntfy is the mandated stack.

## D6. Access model — single trusted local user, no authentication

**Decision**: No accounts, login, sessions, or CSRF-token infrastructure in v1. The
board assumes one trusted user on their own machine/LAN.

**Rationale**: Matches the spec assumption and the whole-project framing (a personal,
single-user, local copilot). Adding auth would be speculative complexity (YAGNI) for
a localhost-bound tool with no multi-user requirement. The localhost-default bind
(D4) is the actual access control for v1; LAN exposure is an explicit user choice.

**Alternatives considered**:
- *Basic auth / a shared password*: deferred — not needed for localhost; can be
  layered on if/when remote access becomes a real requirement.
- *CSRF tokens on the POST forms*: deferred — no cross-origin/authenticated-session
  attack surface exists for a single-user localhost tool; revisit if the board is
  ever exposed beyond the LAN.

## Summary of new dependencies

| Dependency | Purpose | Constitution fit |
|---|---|---|
| `fastapi` | The web surface named in the stack | Named stack; PASS |
| `uvicorn` | ASGI server to run FastAPI locally | Minimal, free, local; PASS (VI) |
| `jinja2` | Server-side HTML templates | Minimal, free, no build step; PASS (VI) |

No other dependencies. No LLM, no external network call, no hosted service.
