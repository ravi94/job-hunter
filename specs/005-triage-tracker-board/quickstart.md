# Quickstart: Triage & Tracker Board (M5)

End-to-end validation that the board lets you triage a scored shortlist and track it
through to interviewing — all locally, with no pipeline work triggered by the UI.
Proves SC-001…SC-008. No live network, LLM, or paid service is required.

## Prerequisites

- M1–M4 complete; project installed in the local venv (`uv sync` / editable install).
- New deps present: `fastapi`, `uvicorn`, `jinja2` (added in this milestone).
- A store with some **scored** jobs. Either:
  - run the real pipeline once (`jobhunter run`), **or**
  - seed a fixture store with a handful of `state='scored'` jobs (with
    `score`/`breakdown`/`matched_skills`, some with a `reason`, some without an
    `apply_url`) — the same fixtures the tests use.

## 1. Launch the board

```bash
# localhost only (safe default — nothing leaves the machine)
jobhunter board

# to open it from your phone on the same Wi-Fi (explicit opt-in):
jobhunter board --host 0.0.0.0 --port 8000
```

Expected: the command prints the serving URL and blocks. Opening the URL redirects to
`/triage`. (Validates C-CLI1, SC-001, SC-007.)

**Precondition check**: with no store present, `jobhunter board` exits non-zero with a
clear "run `jobhunter init` first"-style message and starts no server (C-CLI2).

## 2. Triage the shortlist (US1 → SC-001, SC-002, SC-004)

On `/triage`:
- Confirm one card per `state='scored'` job, **highest score first**.
- Confirm each card shows the **score + component breakdown + matched skills** (never
  a bare number), the **re-rank reason** only when the job has one, and an **apply
  link** only when an apply URL exists. (Validates SC-004, FR-007/008/009/010.)
- Mark one card **Interested** and another **Skip**.
- Expected: each acted card leaves the triage queue immediately; the page redirects
  and re-renders current truth (PRG). **Reload** the page — neither reappears in
  triage. (Validates SC-002, FR-002/003.)

**Empty state**: once every scored job is triaged, `/triage` shows a clear
"nothing to triage" state, HTTP 200, not an error (FR-012).

## 3. Track to interviewing (US3 → SC-005)

On `/tracker`:
- Confirm the job you marked Interested appears under the **Interested** stage; the
  Skipped job appears **nowhere**.
- Confirm jobs are grouped by stage (Interested → Applied → Interviewing) with counts,
  and within a stage grouped by work mode / location (FR-011).
- Advance the Interested job to **Applied**, then to **Interviewing**. Reload after
  each — the stage change persists. (Validates SC-005, FR-004/005, SC-002.)

**Correction**: move an Applied job back to Interested (allowed step-back) and confirm
it succeeds; the job never returns to the triage inbox (C-SM3).

## 4. Illegal transition is rejected (FR-006)

Issue a POST that skips a stage or targets the inbox, e.g.:

```bash
# scored -> interviewing (skips stages) MUST be rejected
curl -i -X POST localhost:8000/jobs/<a-scored-job-id>/transition \
     -d 'to_state=interviewing'
```

Expected: HTTP 400/409, a clear message, and the job's `state` **unchanged** in the
store. An unknown job id returns 404 with nothing written. (Validates FR-006, C-H3.)

## 5. No pipeline work, all local (SC-006, SC-007)

- While using the board, confirm **no** discovery/scoring/LLM/external network call is
  made — the board only reads and writes the local store (FR-014, SC-006). (Observe
  the logs / that no source or LLM trace is emitted by board actions.)
- Confirm the board sends nothing to any third party; with the default localhost bind
  it is not even reachable off-machine. (Validates SC-007, FR-016.)

## 6. Observability (FR-018 / Constitution VIII)

- Tail the app's rotating log file while triaging: each transition emits **one trace**
  carrying `job_id` + `from→to` + outcome + duration under a correlation id, and
  **no** resume/prefs/profile/job-description payload appears anywhere (metadata
  only). (Validates FR-018.)
- Force a handler error (e.g. a transition against a store made read-only) and confirm
  it surfaces via ntfy and returns a generic 500 without leaking payload (C-H4).

## Success criteria coverage

| Criterion | Validated by |
|---|---|
| SC-001 phone triage, no CLI step | §1–2 |
| SC-002 decisions persist across reload/restart | §2, §3 |
| SC-003 triaged never re-shown (incl. after re-run) | §2 reload; re-run `jobhunter run` then re-check `/triage` |
| SC-004 every card explained, no bare number | §2 |
| SC-005 full lifecycle visible by stage | §3 |
| SC-006 no discovery/scoring/network from board | §5 |
| SC-007 all data stays local | §1, §5 |
| SC-008 interactions feel immediate (~1s) | §2–3 (local reads + single UPDATE) |
```
