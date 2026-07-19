---

description: "Task list for M5 — Triage & Tracker Board"
---

# Tasks: Triage & Tracker Board

**Input**: Design documents from `/specs/005-triage-tracker-board/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/)

**Tests**: MANDATORY per Constitution Principle VII (Test-First Development, NON-NEGOTIABLE) — every behavior gets a test written first and observed to fail before implementation. This feature has **no LLM touchpoint**; all logic (transition graph, `set_state`, inbox/tracker queries, card assembly, HTTP handlers) is deterministic and directly testable, with HTTP covered via `fastapi.testclient.TestClient` over a fixture store. No live network/LLM call gates any test (there are none in this feature).

**Organization**: Tasks are grouped by user story so each can be implemented and tested independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: US1 = Triage (P1), US2 = Explainability (P2), US3 = Tracker (P3)

## Path Conventions

Single Python project: `src/jobhunter/`, `tests/` at repo root (matches M1–M4).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Add the serving dependencies and the package/test scaffolding the board needs.

- [X] T001 [P] Add `fastapi`, `uvicorn`, and `jinja2` to `[project.dependencies]` in `pyproject.toml` (the FastAPI serving trio from [research.md](./research.md) D1/summary) and sync the venv. No other dependency changes.
- [X] T002 [P] Create the web package skeleton: `src/jobhunter/web/__init__.py` and the empty `src/jobhunter/web/templates/` directory.
- [X] T003 [P] Add a shared board test fixture under `tests/fixtures/` (or `tests/conftest.py`): a helper that seeds a temp SQLite store with a handful of jobs across states — several `state='scored'` (varied `score`, valid `breakdown`/`matched_skills` JSON, **some with a `reason` and some without**, **at least one with no `apply_url`**), plus one `filtered_out` and one `new` — so every downstream test can build the board over realistic data without the pipeline. Reuse the existing `store` init/upsert helpers.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The transition graph, the validated store write, the app/serving skeleton, and the launch command — all shared by both triage (US1) and tracker (US3).

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T004 [P] Unit test the transition graph in `tests/unit/test_transitions.py`: every legal edge in [contracts/state_machine.md](./contracts/state_machine.md) C-SM1 validates true; every representative illegal edge in C-SM2 validates false (stage skips, `*→scored`/`*→new`, targeting `filtered_out`, self-edges, pipeline-owned sources); and the inbox-return invariant C-SM3 holds (no legal edge targets `scored` or `new`, assertable over the adjacency map) — write first, confirm failing.
- [X] T005 Implement the allowed-transition adjacency map + `is_legal(from_state, to_state)` (and a validate/normalize helper) in `src/jobhunter/web/transitions.py` per [contracts/state_machine.md](./contracts/state_machine.md) — satisfies T004. This map is the single source of truth for legality (no duplicated rules).
- [X] T006 [P] Unit test `set_state` in `tests/unit/test_store_set_state.py`: a legal transition for an existing job writes `state` + refreshes `updated_at` and leaves `first_seen`/`last_seen`/`alerted_at`/`score`/`breakdown`/`matched_skills`/`reason`/content columns untouched (C-SS2); an illegal transition makes **no write** and signals rejection distinctly (C-SS3); a missing `job_id` returns `False` and writes nothing (C-SS4) — write first, confirm failing.
- [X] T007 Implement `set_state(job_id, to_state, path=None) -> bool` in `src/jobhunter/store/db.py`: load current `state`, consult `web.transitions` (T005), then apply the atomic UPDATE or reject — satisfies T006 ([contracts/state_machine.md](./contracts/state_machine.md) C-SS1–C-SS5). Depends on T005.
- [X] T008 Implement the FastAPI app factory in `src/jobhunter/web/app.py`: create the app, configure Jinja2 templates (`web/templates/`), register the route skeletons (`GET /` → redirect `/triage`, `GET /triage`, `GET /tracker`, `POST /jobs/{job_id}/transition`) as stubs, and wire observability — a correlation id minted/threaded per action via `obs` and an exception handler routing unhandled errors to `obs.notify_error` returning a generic 500 (metadata only) per [contracts/http.md](./contracts/http.md) C-H4. Depends on T002.
- [X] T009 [P] Create the mobile-first base layout `src/jobhunter/web/templates/base.html` (shared layout + inline mobile-first CSS, nav between Triage/Tracker). Depends on T002.
- [X] T010 [P] Unit test the `board` CLI command in `tests/unit/test_cli_board.py` (mirroring `test_cli_score.py`): a missing store exits non-zero with an actionable message and starts no server (C-CLI2); `--host`/`--port` are parsed and passed to the server launch with the uvicorn run patched (no real bind); the handler imports/invokes no discovery/scoring/LLM path (manual-only, C-CLI3) — write first, confirm failing.
- [X] T011 Add the `board` subcommand + `_board_handler` in `src/jobhunter/cli.py`: `board [--host 127.0.0.1] [--port 8000]`, check the store precondition, print the serving URL, and launch uvicorn on the `web.app` factory — satisfies T010 ([contracts/cli.md](./contracts/cli.md)). Depends on T008.

**Checkpoint**: Transition rules, the validated write, the serving skeleton, and the launch command all exist and are tested — user stories can now begin.

---

## Phase 3: User Story 1 - Triage the ranked shortlist (Priority: P1) 🎯 MVP

**Goal**: The scored inbox renders highest-first and each job can be moved to Interested or Skip, persisted and never re-shown.

**Independent Test**: Seed scored jobs, open `/triage`, mark some Interested and some Skip; each leaves the queue, the decision survives a reload, and the tracker (not yet built) is not required.

### Tests for User Story 1 (MANDATORY — write first, confirm failing) ⚠️

- [X] T012 [P] [US1] Unit test the triage inbox view-model in `tests/unit/test_web_views.py`: returns only `state='scored'` jobs, ordered by **descending score** with ties broken by `id`, excludes triaged/`new`/`filtered_out` jobs, and yields an empty result for an empty inbox ([data-model.md](./data-model.md) §4.2) — write first, confirm failing.
- [X] T013 [P] [US1] Integration test triage HTTP in `tests/integration/test_board_http.py` via `TestClient` over the fixture store: `GET /triage` → 200 listing the scored jobs in descending-score order; `POST /jobs/{id}/transition` with `to_state=interested` → 303 redirect to `/triage` and the job leaves the inbox on the next GET (PRG); `to_state=skipped` → 303 and excluded thereafter; an illegal `to_state` → 400/409 with state **unchanged**; an unknown id → 404 with nothing written; an empty store → 200 empty state, not an error ([contracts/http.md](./contracts/http.md) C-H1/C-H3) — write first, confirm failing.

### Implementation for User Story 1

- [X] T014 [US1] Implement the triage inbox view-model (query `state='scored'`, order by score desc then id) in `src/jobhunter/web/views.py` — satisfies T012.
- [X] T015 [US1] Implement the `GET /triage` handler in `src/jobhunter/web/app.py` and `src/jobhunter/web/templates/triage.html`: one card per inbox job with **Interested** and **Skip** POST forms, plus the empty state. Depends on T009, T014.
- [X] T016 [US1] Implement the `POST /jobs/{job_id}/transition` handler in `src/jobhunter/web/app.py`: read form `to_state`, call `set_state`, and on success respond **303** redirecting to the originating view; map an illegal transition to **400/409** (state unchanged), an unknown id to **404**, and a bad `to_state` to **400** ([contracts/http.md](./contracts/http.md) C-H3) — satisfies T013. Depends on T007.
- [X] T017 [US1] Add observability to the transition handler (Constitution VIII / FR-018): emit one trace per transition carrying `job_id` + `from→to` + outcome + duration under the correlation id, **metadata only** — never resume/prefs/profile/job-description payload; confirm handler errors route to `obs.notify_error` (wired in T008). Depends on T016.

**Checkpoint**: US1 is fully functional and independently testable — the MVP (triage from a phone) works end to end.

---

## Phase 4: User Story 2 - See why a role ranked where it did (Priority: P2)

**Goal**: Every card shows the full explanation — score, component breakdown, matched skills, optional re-rank reason, apply link — so no bare number is ever surfaced.

**Independent Test**: Open a card and confirm it shows score + breakdown + matched skills, shows the re-rank reason only when present, renders cleanly when it/the apply URL is absent, and labels proxy signals as inferred.

### Tests for User Story 2 (MANDATORY — write first, confirm failing) ⚠️

- [X] T018 [P] [US2] Unit test the card view-model in `tests/unit/test_web_views.py`: score + parsed `breakdown` components + `matched_skills` are always present; `rerank_reason` is populated from `reason` when present and is absent (not empty-string noise) when `reason` is null; `apply_url` is carried only when present; a proxy-derived component (e.g. WLB-from-company-type) is flagged as inferred ([data-model.md](./data-model.md) §4.1, FR-007/008/009) — write first, confirm failing.
- [X] T019 [P] [US2] Integration test explanation rendering in `tests/integration/test_board_http.py`: a rendered triage card shows the breakdown and matched skills (no bare score); a job **with** a `reason` shows it and a job **without** renders cleanly; a job **missing `apply_url`** still renders with the rest of the card intact ([contracts/http.md](./contracts/http.md) rendering rules) — write first, confirm failing.

### Implementation for User Story 2

- [X] T020 [US2] Implement the per-card view-model in `src/jobhunter/web/views.py`: parse `breakdown`/`matched_skills` JSON into display components, map `reason`→optional `rerank_reason`, carry `apply_url` only when present, and flag proxy-derived components as inferred — satisfies T018.
- [X] T021 [US2] Render the full explanation via a shared card partial (`src/jobhunter/web/templates/_card.html`) used by `triage.html`: score + breakdown + matched skills always shown, re-rank reason and apply link conditional, proxy signals labelled **inferred**, optional fields degrading cleanly — satisfies T019. Depends on T020, T015.

**Checkpoint**: US1 + US2 both work — triage decisions are now made against trustworthy, fully-explained cards.

---

## Phase 5: User Story 3 - Track applications through to interviewing (Priority: P3)

**Goal**: Interested jobs appear on a tracker grouped by stage (Interested → Applied → Interviewing) and by work mode/location, and advance forward (with bounded corrections) persistently.

**Independent Test**: With jobs in Interested, open `/tracker`, advance one to Applied and another to Interviewing; each persists across reload and stage counts update; skipped jobs never appear.

### Tests for User Story 3 (MANDATORY — write first, confirm failing) ⚠️

- [X] T022 [P] [US3] Unit test the tracker view-model in `tests/unit/test_web_views.py`: returns `state IN ('interested','applied','interviewing')` grouped by stage in fixed order with per-stage counts, sub-grouped by work mode/location within a stage, excluding `skipped` and `scored`; empty stages yield empty groups ([data-model.md](./data-model.md) §4.3, FR-011) — write first, confirm failing.
- [X] T023 [P] [US3] Integration test tracker HTTP in `tests/integration/test_board_http.py`: `GET /tracker` → 200 rendering the three stages grouped (skipped/scored absent); `interested→applied` then `applied→interviewing` POSTs each 303-redirect to `/tracker` and persist; a step-back correction `applied→interested` is accepted; a stage-skip `scored→interviewing` / `skipped→interviewing` is rejected 400/409 with state unchanged ([contracts/http.md](./contracts/http.md) C-H2/C-H3, [contracts/state_machine.md](./contracts/state_machine.md) C-SM1/C-SM2) — write first, confirm failing.

### Implementation for User Story 3

- [X] T024 [US3] Implement the tracker view-model (query the three stages, group by stage then work mode/location, with counts) in `src/jobhunter/web/views.py` — satisfies T022.
- [X] T025 [US3] Implement the `GET /tracker` handler in `src/jobhunter/web/app.py` and `src/jobhunter/web/templates/tracker.html`: grouped stages reusing the shared `_card.html` partial (US2), each card offering its next-stage action plus any allowed correction, and per-stage/overall empty states — satisfies T023. Depends on T024, T021.
- [X] T026 [US3] Confirm the shared `POST /jobs/{job_id}/transition` handler (T016) redirects tracker-origin actions back to `/tracker` and correctly applies the tracker forward + correction edges — extend the origin-redirect logic if needed; no new endpoint. Depends on T016.

**Checkpoint**: All three user stories are independently functional — the full v1 spine (discover → score → orchestrate → triage → track) is complete.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Documentation and end-to-end validation.

- [X] T027 [P] Update `README.md`: the `jobhunter board` command and `--host`/`--port` flags, the localhost-default privacy note and LAN opt-in for phone access, and that it composes over the existing store with **no schema change and no scheduler** (read + triage/track only).
- [X] T028 [P] Add an M5 entry to `CHANGELOG.md` (triage/tracker board, new `state` values, `set_state`, `board` command; no schema change).
- [X] T029 Run [quickstart.md](./quickstart.md) end-to-end over a seeded fixture store (localhost) and confirm SC-001…SC-008 are met; fix any gaps.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately.
- **Foundational (Phase 2)**: Depends on Setup — **BLOCKS all user stories**.
- **User Stories (Phase 3–5)**: All depend on Foundational. US1 is the MVP; US2 hardens US1's cards; US3 is independent of US1/US2 at the data layer but reuses the US2 card partial for consistent rendering.
- **Polish (Phase 6)**: Depends on the desired user stories being complete.

### User Story Dependencies

- **US1 (P1)**: Depends only on Foundational. Standalone MVP.
- **US2 (P2)**: Best sequenced after US1 (it enriches the card US1 renders and introduces the shared `_card.html` partial). Independently testable via the card view-model tests.
- **US3 (P3)**: Depends on Foundational (transitions + `set_state`) and reuses the US2 `_card.html` partial (T025 depends on T021). Its transition handling reuses the US1 handler (T026 depends on T016).

### Within Each User Story

- Tests MUST be written and observed to FAIL before implementation (Constitution VII).
- View-model (query/assembly) before handler/template; core handler before observability/redirect polish.

### Parallel Opportunities

- Setup: T001, T002, T003 can run together.
- Foundational: the two test-first pairs and the two skeleton files parallelize — T004 ‖ T006 ‖ T009 ‖ T010 (different files), then their implementations (T005, T007, T008, T011) respecting the noted depends-on.
- Within a story, the write-first tests marked [P] run together (T012 ‖ T013; T018 ‖ T019; T022 ‖ T023).
- Polish: T027 ‖ T028.

---

## Parallel Example: Foundational Phase

```bash
# Write-first tests + skeleton files together (different files):
Task: "Unit test transition graph in tests/unit/test_transitions.py"        # T004
Task: "Unit test set_state in tests/unit/test_store_set_state.py"           # T006
Task: "Create mobile-first base layout in src/jobhunter/web/templates/base.html"  # T009
Task: "Unit test board CLI in tests/unit/test_cli_board.py"                 # T010
```

## Parallel Example: User Story 1

```bash
# Write-first tests together:
Task: "Unit test triage inbox view-model in tests/unit/test_web_views.py"       # T012
Task: "Integration test triage HTTP in tests/integration/test_board_http.py"    # T013
```

---

## Implementation Strategy

### MVP First (User Story 1 only)

1. Phase 1 Setup → 2. Phase 2 Foundational (CRITICAL — blocks all stories) → 3. Phase 3 US1.
4. **STOP and VALIDATE**: triage a scored shortlist from a phone end to end (SC-001/002/003).
5. This alone is a shippable, useful board.

### Incremental Delivery

1. Setup + Foundational → serving skeleton ready.
2. US1 → triage works → demo (MVP).
3. US2 → cards fully explained → demo.
4. US3 → tracking to interviewing → demo. v1 spine complete.

---

## Notes

- [P] = different files, no dependency on an incomplete task.
- This feature has **no LLM/network touchpoint** — no provider-swap/schema-validation LLM tests apply; all tests are deterministic (unit + `TestClient`).
- **No schema change**: board states reuse the existing `state` column; the only new store write is `set_state`.
- Verify each test fails before implementing; commit after each task or logical group.
- Stop at any checkpoint to validate a story independently.
