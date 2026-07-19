# Changelog

All notable changes to job-hunter are documented here, grouped by milestone/user
story. Format loosely follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### M5 — triage & tracker board (complete; see [specs/005-triage-tracker-board/](specs/005-triage-tracker-board/))

- Added `jobhunter board [--host HOST] [--port PORT]` — a local, mobile-first
  FastAPI web board served over the existing store. **No schema change**: the
  board reuses the existing `state` column and its only store write is a single
  validated transition. It is manual and user-launched — no discovery, scoring,
  LLM, or network call, and no scheduler. Binds `127.0.0.1` by default (no data
  leaves the machine); a LAN address (`--host 0.0.0.0`) is an explicit opt-in
  for phone access. Fails fast with a non-zero exit if the store doesn't exist.
- **New `state` values** — extended the lifecycle vocabulary with the board-owned
  decision states `interested`, `skipped`, `applied`, `interviewing` (alongside
  the pipeline-owned `new`/`filtered_out`/`scored`). Encoded the legal lifecycle
  as a single allowed-transition graph (`web/transitions.py`) that is the sole
  source of truth for both the store write and the web layer — no legal edge
  targets `scored`/`new`, so a triaged job can never re-enter the inbox (FR-003).
- **`set_state`** — one new store primitive: validates `(current, to_state)`
  against the transition graph before any write, applies `state` + `updated_at`
  atomically on a legal edge (leaving score/breakdown/matched_skills/reason and
  every other column untouched), rejects an illegal edge with no write
  (`IllegalTransition`, distinct from a missing job's `False`).
- **US1 (MVP, triage)** — `/triage` renders the scored inbox highest-first; each
  card offers **Interested**/**Skip** as post/redirect/get transitions, and a
  decision moves the job out of the inbox for good. Every transition emits one
  metadata-only trace (`job_id` + `from→to` + outcome + duration) under a
  per-request correlation id; unhandled handler errors route to
  `obs.notify_error` and return a generic 500 (no payload leaked).
- **US2 (explainability)** — every card carries the full explanation via a shared
  `_card.html` partial: score + parsed component breakdown + matched skills are
  always shown (never a bare number), the re-rank reason and apply link render
  only when present, and proxy-derived components are labelled **inferred** vs.
  measured (FR-009).
- **US3 (tracker)** — `/tracker` groups the roles you marked Interested by stage
  (**Interested → Applied → Interviewing**) with per-stage counts, sub-grouped by
  work mode / location, reusing the same card partial. Each card advances to its
  next stage with bounded step-back corrections; `skipped`/`scored` appear in
  neither view.
- Added the FastAPI serving trio (`fastapi`, `uvicorn`, `jinja2`) as
  dependencies; form bodies are parsed with the stdlib (`parse_qs`), so no
  `python-multipart` dependency is pulled in.

### M4 — pipeline orchestrator (complete; see [specs/004-run-orchestrator/](specs/004-run-orchestrator/))

- Added `jobhunter run [--source NAME]... [--dry-run] [--rerank]` — composes
  `discover` then `score` into the whole pipeline under one shared run id,
  ending with one combined summary. Adds no new schema and no scheduler (manual
  trigger only). A single dead discovery source is isolated (the healthy
  sources' jobs still flow through to scoring and the run still exits `0`);
  `--dry-run` rehearses the full pipeline, writing nothing and sending no alert.

### M3 — job scoring, filtering & alerting (complete; see [specs/003-job-scoring-filtering/](specs/003-job-scoring-filtering/))

- **Schema v2** — Bumped the `jobs` store to schema version 2, adding the
  write-once `alerted_at` column. Existing v1 stores are migrated in place via
  `ALTER TABLE` on `init` — no rows are disturbed.
- Added a local embeddings client (Ollama `mxbai-embed-large`, used for the
  `scope` score component) that returns `None` on any failure instead of
  raising, so callers get a clean fallback signal — never a live-call
  dependency.
- **US1 (MVP, complete)** — Landed the scoring engine: the hard-filter gate
  (`prefs.yaml` locations / work modes / company types / comp floor / seniority
  floor, with missing data treated as pass-through), the composite scorer
  (`comp`/`stability`/`work_life_balance`/`scope` components, with a
  keyword-overlap fallback when embeddings are unavailable), and the
  `filter → score → persist` orchestrator (filtered jobs → `state=filtered_out`
  with a reason; survivors → `state=scored` with `score`/`breakdown`/
  `matched_skills` written atomically; `dry_run` reports counts but writes
  nothing). Wired up as `jobhunter score [--dry-run]`, printing the
  `filtered_out`/`scored`/`alerted`/`reranked` run summary; the embeddings call
  is traced (metadata only) with the keyword-overlap fallback logged, and a
  whole-run failure fires the existing ntfy error signal.
- **Fixed** — `matched_skills` was scoring each profile skill's *embedding*
  against the job text, which put every skill in a razor-thin similarity band
  regardless of relevance (e.g. a Go-only posting "matched" Java, Cassandra,
  and Snowflake purely because they're all embedding-close to "backend
  software"). `matched_skills` now requires a literal, word-boundary-aware hit
  in the job's title/description — the per-skill evidence beneath `scope`, not
  a second semantic signal — so it no longer depends on the embeddings
  endpoint at all. `scope`'s aggregate embedding similarity is unchanged.
- **US2 (complete)** — Hardened explainability: `score` and `breakdown` are
  always written together (never one without the other), and the CLI summary
  now surfaces the top-scoring job's title plus its top contributing factor
  (`format_breakdown`) without a separate query.
- **US3 (complete)** — Added threshold alerting: generalized `obs.notify_error`
  into a shared `obs.notify(message)`, added a write-once `mark_alerted`
  store seam, and wired an alert step into the orchestrator — a `state=scored`
  job at/above `alerting.score_threshold` with `alerted_at IS NULL` gets
  exactly one ntfy push, ever, up to `alerting.max_alerts_per_run` per run.
  Already-alerted jobs are never revisited, no matter how many times `score`
  reruns. `--dry-run` reports the count that *would* alert but sends nothing.
- **US4 (complete)** — Added the optional `--rerank` qualitative pass: extended
  the `LLMProvider` seam with `rerank(candidates, profile) -> dict[str, str]`,
  implemented by `ClaudeCLIProvider` as a single `claude -p` call; the new
  `scoring/rerank.py` orchestrator bounds this run's scored survivors to the
  top ~25 by `score`, redacts each candidate to `id`/`title`/`description`/
  `matched_skills` (never `prefs.yaml` or tracking state), calls the provider
  exactly once, and writes each returned reason back onto its job. A provider
  failure/timeout is caught and never affects already-persisted scores/alerts.
  Strictly opt-in — base scoring never constructs a provider or calls an LLM
  unless `--rerank` is passed.

### M2 — job discovery, normalization & dedup (see [specs/002-job-discovery-dedup/](specs/002-job-discovery-dedup/))

- **US1 (MVP)** — Added `jobhunter discover`: fetches from JSearch, normalizes
  each posting into the canonical `Job` shape, classifies work mode, dedups
  within the run, and persists genuinely new jobs (`state=new`) into `jobs.db`.
- **US2** — Made repeated `discover` runs idempotent: already-seen jobs only
  advance `last_seen` (never re-added, never reset off a later `state` like
  `interested`); the run summary distinguishes `new` vs `seen` counts.
- **US3** — Added the Adzuna India source, run alongside JSearch through the
  common `JobSource` interface with per-source failure isolation (one dead
  source never fails the run) and cross-source dedup (the same role posted on
  both sources collapses into a single stored record).
- Source credentials (`JSEARCH_API_KEY`, `ADZUNA_APP_ID`/`ADZUNA_APP_KEY`) can
  now be supplied via a `.env` file (see `.env.example`), loaded automatically
  on every run; exported environment variables still take precedence.

## M1 — resume/profile/preferences foundation (see [specs/001-resume-profile-prefs/](specs/001-resume-profile-prefs/))

- **US1** — Added `jobhunter profile <resume.pdf>`: turns a resume into a
  validated, atomically persisted `profile.json` (extract → structure via
  Claude → write).
- **US2** — Added `jobhunter prefs init` to seed a hand-editable `prefs.yaml`
  via a guided interview; `jobhunter prefs validate` checks it (field-named
  errors, weight-sum warnings).
- **US3** — Added `jobhunter db init`: creates the durable SQLite job store
  (`jobs.db`) idempotently, with the full `jobs` schema (`user_version`) that
  later milestones (discovery, scoring, triage) populate.
