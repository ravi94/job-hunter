# Implementation Plan: Triage & Tracker Board

**Branch**: `005-triage-tracker-board` | **Date**: 2026-07-18 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-triage-tracker-board/spec.md`

## Summary

M5 is the last milestone of the v1 spine: a mobile-first, self-hosted web board
that turns the ranked shortlist the pipeline produces into human decisions. It has
two surfaces over the **existing SQLite jobs store** — a **triage** view (the
`state='scored'` inbox, highest score first, each job decided Interested or Skip)
and a **tracker** view (Interested → Applied → Interviewing, grouped by stage and
by work mode / location). Every card shows the persisted explanation (score,
component breakdown, matched skills, optional re-rank reason) and an apply link, so
the board never surfaces a bare number.

Technical approach: a small **FastAPI** app (server-rendered HTML via Jinja2, the
post/redirect/get pattern for transitions — no SPA, no build step, no JSON API for
v1) added as a new `web/` package, launched by a new `jobhunter board` CLI
subcommand (uvicorn, bound to localhost by default). The board is a **read + state-
transition surface only**: it performs no discovery, scoring, LLM, or network work
(FR-014) and adds **no schema change** — the human-decision states
(`interested`, `skipped`, `applied`, `interviewing`) live in the job's existing
`state` column (schema stays v2). The one genuinely new store primitive is a
**validated state-transition write** (`set_state`) that enforces the allowed
transition graph and rejects illegal moves (FR-006); everything else reuses
`list_jobs_by_state`, `get_job`, and the existing `obs` (correlation id, tracing,
ntfy-on-error) and `config` infrastructure. All logic — transition validation,
inbox/tracker queries, card view-model assembly — is deterministic and TDD-tested;
the HTTP handlers are thin wrappers over it.

## Technical Context

**Language/Version**: Python 3.11+ (matches M1–M4).

**Primary Dependencies**: **New**: `fastapi`, `uvicorn` (ASGI server), `jinja2`
(server-side templates). All three are the constitution's named stack (FastAPI is
listed; uvicorn/jinja2 are the standard, dependency-light way to serve it).
**Reused unchanged**: the `store` module (`list_jobs_by_state`, `get_job`,
plus the new `set_state`), `obs` (run/correlation id, `trace`, `notify_error`),
`config` (store path, app home), and the scored fields the scorer already persists
(`score`, `breakdown`, `matched_skills`, `reason`). No new LLM touchpoint; no
discovery source touched.

**Storage**: The existing M1–M4 SQLite store (`jobs.db`). **No schema change** —
board states reuse the existing `state` column; schema stays at version 2. The
board is the first component that *writes* the post-scoring lifecycle states, via a
single validated transition function; all writes go through the store (Constitution:
single source of truth).

**Testing**: `pytest`. TDD is mandatory (Constitution VII). Unit tests cover the
transition-validation graph (each legal edge succeeds, each illegal edge is rejected
and leaves state unchanged), the triage-inbox and tracker queries (correct jobs,
correct ordering/grouping, triaged jobs excluded), and card view-model assembly
(explanation always present, re-rank reason optional, missing apply URL tolerated).
FastAPI endpoints are tested with `fastapi.testclient.TestClient` against a fixture
store: GET renders the expected jobs, POST performs the transition and redirects
(PRG), an illegal transition is rejected, and empty states render without error. No
live network/LLM call is a pass condition (there are none in this feature).

**Target Platform**: Local macOS (single-user). Served over HTTP on the local
machine; **manual trigger only** — the board is started by the user (`jobhunter
board`) and does not schedule or run the pipeline (Constitution: no always-on
scheduler this milestone). Primary client is a phone on the same local network.

**Project Type**: Single Python project (CLI + library + a thin local web surface),
extending the M1–M4 package. Server-rendered HTML; no separate frontend project, no
JS framework, no build toolchain.

**Performance Goals**: Not throughput-sensitive — one local user, a shortlist in the
low hundreds. Page load and each triage/tracker action should feel immediate
(≈1 s or less, SC-008); this is trivially met by direct SQLite reads and a single
UPDATE per action.

**Constraints**: **No data leaves the machine** (FR-016 / SC-007) — the board binds
to localhost by default and sends nothing to any third party. **Explainability**
(Constitution V): every card shows the breakdown; proxy signals (e.g. WLB-from-
company-type) are labelled as inferred. **Idempotent state** (Constitution IV): the
board only advances lifecycle states forward (plus bounded corrections) and never
re-shows a triaged job. **Observability** (Constitution VIII): each board action is
traced under a correlation id (metadata only — job id + transition, never
resume/prefs/profile payloads), logs go to the existing rotating file, and handler
errors surface via ntfy.

**Scale/Scope**: Single user, one SQLite store, one locally-served board. Out of
scope: authentication/multi-user, running the pipeline from the UI, scheduling,
notes/attachments per job, and any JSON/public API — all deferred.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Assessment | Status |
|---|---|---|
| I. Explicit LLM Provider Boundaries | The board adds **no LLM touchpoint** — it only reads already-persisted scores and writes state. No `prefs.yaml`/profile/resume/tracking payload crosses any external boundary; nothing is sent to any provider. | PASS (N/A) |
| II. Bounded Usage, Zero Incremental Cost | No LLM or paid-API usage introduced. FastAPI/uvicorn/jinja2 are free, local, and add no per-job or network cost. Zero incremental spend. | PASS |
| III. Ethical Boundaries (NON-NEGOTIABLE) | The board **never auto-applies** — it records the user's decision and links out to the posting; a human remains the actor for every application (FR-002/010, spec US1/US3). No scraping, no new source. | PASS |
| IV. Monitor, Not Search (Idempotent State) | Triaged jobs are excluded from the inbox by state, so a later re-scoring run never re-surfaces a decided role (FR-003, SC-003). Transitions are validated and idempotent; the board reads current persisted truth on reload (FR-017). | PASS |
| V. Explainable Ranking | Every card shows score + component breakdown + matched skills + optional re-rank reason (FR-007/008/009); a bare number is never surfaced, and proxy signals are labelled inferred. The board is the surface Principle V was written for. | PASS |
| VI. Deterministic Simplicity (YAGNI) | Server-rendered HTML with PRG, no SPA/JS framework/build step, no JSON API, no agent framework, no scheduler. All logic is plain deterministic Python behind thin handlers. New deps limited to the minimal FastAPI serving trio. | PASS |
| VII. Test-First Development (NON-NEGOTIABLE) | Transition-graph validation, inbox/tracker queries, and card assembly are deterministic and tested first; endpoints are covered with `TestClient` against a fixture store. No live call gates any test. | PASS |
| VIII. Observable by Default | Each board action mints/threads a correlation id and is traced (job id + from→to state; metadata only), logs to the existing rotating file, and handler errors route to `obs.notify_error`. No hosted observability service. | PASS |

**Technology & Operational Constraints**: New deps (fastapi/uvicorn/jinja2) are
justified by the milestone (the board *is* the FastAPI surface named in the stack)
and stay within Principles II/VI. **Single source of truth** upheld — all state
transitions go through the store; the board holds no separate persistence.
**Filter-before-score** is unaffected (the board does no scoring). **Scheduling**
stays manual — the board is user-launched and never runs the pipeline.

**Result**: PASS — no violations. Complexity Tracking not required.

**Post-design re-check (after Phase 1)**: The design adds **one** store primitive
(`set_state`, a validated single-column UPDATE), **no** schema change, and a
self-contained `web/` package of thin handlers over deterministic helpers. It
introduces no persisted field beyond reusing `state`, no background job, and no
external call. Re-check result: **PASS** — the board stays a thin, explainable,
local read/transition surface, consistent with Principles IV, V, and VI.

## Project Structure

### Documentation (this feature)

```text
specs/005-triage-tracker-board/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── cli.md           # `jobhunter board` command surface (flags, binding, exit codes)
│   ├── http.md          # HTTP routes: triage/tracker GET + transition POST (PRG), errors
│   └── state_machine.md # Allowed state-transition graph + set_state store contract
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created here)
```

### Source Code (repository root)

```text
src/jobhunter/
├── web/                        # NEW package — the local board surface
│   ├── __init__.py
│   ├── app.py                  # FastAPI app factory: routes, Jinja2 config, obs wiring
│   ├── views.py                # Deterministic view-model assembly: inbox list,
│   │                           #   tracker groups, per-card explanation (score,
│   │                           #   breakdown, matched skills, re-rank reason, apply url)
│   ├── transitions.py          # Allowed-transition graph + validate(); the single
│   │                           #   place a triage/tracker move is checked
│   └── templates/              # Jinja2 server-rendered, mobile-first HTML
│       ├── base.html           #   shared layout + inline mobile-first CSS
│       ├── triage.html         #   scored inbox: one card per job, Interested/Skip
│       └── tracker.html        #   Interested/Applied/Interviewing, grouped
├── store/
│   └── db.py                   # EDITED — add validated set_state(job_id, to_state);
│                               #   reuse list_jobs_by_state, get_job unchanged
├── obs.py                      # REUSED (correlation id, trace, notify_error) — no change
├── config.py                   # REUSED (store path, app home) — no change
└── cli.py                      # EDITED — add `board` subcommand (_board_handler):
                                #   launch uvicorn on the app, --host/--port flags

tests/
├── unit/
│   ├── test_transitions.py     # NEW — legal edges pass; illegal edges rejected,
│   │                           #   state unchanged (transition graph, FR-006)
│   ├── test_web_views.py       # NEW — inbox/tracker queries + card view-model:
│   │                           #   ordering, grouping, triaged excluded, explanation
│   │                           #   always present, re-rank reason optional, missing url
│   └── test_store_set_state.py # NEW — set_state writes state + updated_at, rejects
│                               #   illegal target, no-op on unknown id
└── integration/
    └── test_board_http.py      # NEW — TestClient over a fixture store: triage/tracker
                                #   GET render, transition POST + redirect (PRG),
                                #   illegal transition rejected, empty-state render
```

**Structure Decision**: Single Python project, extending `src/jobhunter/`. A new
self-contained `web/` package (mirroring the `discovery/`/`scoring/`/`pipeline/`
package convention) holds the app, its deterministic helpers, and templates; the
store gains exactly one new validated write; `cli.py` gains one subcommand. No other
production file changes and no schema/store migration. This keeps the board a
clearly-bounded surface layer over the M1–M4 store rather than diffusing UI or
transition logic into the pipeline stages.

## Complexity Tracking

> No Constitution Check violations. This section intentionally left empty — the
> board adds only the minimal FastAPI serving dependencies, one validated store
> write, and a thin server-rendered surface, with no schema change, no scheduler,
> no JSON/public API, and no speculative abstraction.
