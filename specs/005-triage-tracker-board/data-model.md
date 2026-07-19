# Phase 1 Data Model: Triage & Tracker Board

The board introduces **no new persisted entity and no schema change**. It reads the
existing `jobs` table (schema v2) and writes only the `state` column (plus the
store-managed `updated_at`) via a single validated transition. This document defines
the state vocabulary, the transition graph, and the read-only view-models the web
layer assembles for rendering.

## 1. The `jobs.state` lifecycle (existing column, extended vocabulary)

`state` already exists (`TEXT NOT NULL DEFAULT 'new'`). Its values now span the full
lifecycle. The board owns writes to the **decision** states only; the pipeline owns
the rest.

| State | Set by | Meaning | On the board? |
|---|---|---|---|
| `new` | discovery (M2) | discovered, not yet scored | no |
| `filtered_out` | scoring (M3) | failed a hard filter; carries `reason` | no |
| `scored` | scoring (M3) | scored, awaiting a human decision — **the triage inbox** | triage view |
| `interested` | **board (M5)** | user wants to pursue | tracker (stage 1) |
| `skipped` | **board (M5)** | user declined | no (excluded from both views) |
| `applied` | **board (M5)** | user has applied | tracker (stage 2) |
| `interviewing` | **board (M5)** | user is interviewing | tracker (stage 3) |

Only `scored`, `interested`, `skipped`, `applied`, `interviewing` are reachable by
the board. `new` and `filtered_out` are pipeline-owned and never targets of a board
write.

## 2. Transition graph (the only writes the board makes)

A board action is valid **iff** `(from, to)` is an edge below. Any other pair is
rejected and the job's `state` is left unchanged (FR-006). See
[contracts/state_machine.md](./contracts/state_machine.md) for the authoritative
adjacency map the code and tests share.

```text
                 ┌─────────┐
   triage inbox  │ scored  │
                 └────┬────┘
          Interested  │  Skip
             ┌────────┴────────┐
             ▼                 ▼
       ┌───────────┐     ┌──────────┐
       │ interested │◄────│ skipped  │   (un-skip: skipped → interested)
       └─────┬─────┘     └──────────┘
       Applied │  ▲ step-back (applied → interested)
             ▼  │
        ┌─────────┐
        │ applied │
        └────┬────┘
   Interviewing │  ▲ step-back (interviewing → applied)
             ▼  │
      ┌──────────────┐
      │ interviewing │
      └──────────────┘
```

**Legal edges** (7): `scored→interested`, `scored→skipped`, `interested→applied`,
`applied→interviewing`, `skipped→interested`, `applied→interested`,
`interviewing→applied`.

**Illegal by construction** (representative): `scored→interviewing` (stage skip),
`skipped→interviewing` (stage skip), `interested→scored` / any `*→scored` /
`*→new` (re-entering triage — protects FR-003), `*→filtered_out`, and every self-edge
(`x→x`, a no-op is not a transition).

**Invariant**: no legal edge targets `scored` or `new`, so **a job that has left the
triage inbox can never return to it** — the mechanism behind FR-003 / SC-003 (a
re-scoring run also never resets a decided job, per the existing store's
`touch_last_seen` leaving `state` untouched).

## 3. Store write contract: `set_state`

The one new store primitive. Full contract in
[contracts/state_machine.md](./contracts/state_machine.md).

- **Signature (conceptual)**: `set_state(job_id, to_state) -> bool`
- **Validates**: the job exists; `(current_state, to_state)` is a legal edge. On an
  illegal edge it makes **no write** and signals rejection (raises a domain error or
  returns a rejection result — see contract) so the handler can respond without
  corrupting state.
- **Writes**: `state = to_state` and refreshes `updated_at` (store audit timestamp),
  in one atomic UPDATE. Leaves `first_seen`, `last_seen`, `alerted_at`, `score`,
  `breakdown`, `matched_skills`, `reason`, and all content columns untouched.
- **Returns**: `True` when a transition was applied; `False` (no-op) if the job id is
  absent. Illegal-but-existing transitions are a rejection, distinct from a missing
  job.

## 4. Read view-models (in-memory, assembled by `web/views.py`)

These are derived per-request from store reads; none are persisted.

### 4.1 TriageCard / TrackerCard (per-job view-model)

Assembled from a job record. Every card carries the full explanation so the UI never
shows a bare score (FR-007/009).

| Field | Source column | Notes |
|---|---|---|
| `id` | `id` | used as the POST transition target |
| `title`, `company` | `title`, `company` | headline |
| `location`, `city`, `country`, `work_mode` | same | used for tracker grouping (§4.3) |
| `score` | `score` | overall composite |
| `breakdown` | `breakdown` (JSON) | parsed into component contributions for display |
| `matched_skills` | `matched_skills` (JSON) | the literal skill hits |
| `rerank_reason` | `reason` | **optional** — shown only when present (FR-008) |
| `apply_url` | `apply_url` | rendered as a link **only when present** (FR-010) |
| `state` | `state` | drives which actions the card offers |

**Rules**: `rerank_reason` and `apply_url` are optional and their absence must render
cleanly (spec edge case "missing card details"). Proxy-derived components (e.g. WLB
from company type) are labelled as inferred, not measured (FR-009 / Constitution V).

### 4.2 Triage inbox (US1)

- **Query**: jobs where `state = 'scored'`.
- **Order**: descending `score` (highest first — FR-001). Ties broken by `id` for a
  deterministic order.
- **Empty state**: an explicit "nothing to triage" view, never an error (FR-012).

### 4.3 Tracker groups (US3)

- **Query**: jobs where `state IN ('interested','applied','interviewing')`.
- **Primary grouping**: by stage, in fixed order Interested → Applied → Interviewing,
  each with a count.
- **Secondary grouping**: within a stage, grouped by work mode and location (FR-011)
  so the user scans by how they search.
- `skipped` jobs appear in neither view.
- **Empty state**: explicit "nothing tracked yet" per stage / overall (FR-012).

## 5. What is explicitly NOT modelled (v1)

- No per-job notes, tags, dates, or application history (a stage is a single enum
  value, not a timeline) — deferred.
- No new columns, no `applications` table, no schema migration.
- No user/account entity — single trusted local user (research D6).
