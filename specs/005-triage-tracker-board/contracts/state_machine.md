# Contract: State Machine & `set_state` Store Write

The authoritative definition of the board's lifecycle transitions and the single
validated store write that applies them. Shared by `web/transitions.py` (validation)
and `store/db.py` (`set_state`), and exercised directly by unit tests.

## Allowed-transition graph

Represented as an adjacency map `from_state -> {allowed to_states}`. This is the
**only** source of truth for legality; both the store write and the web layer consult
it (no duplicated rules).

```text
scored        -> { interested, skipped }
interested    -> { applied, skipped }                # forward + skip
applied       -> { interviewing, interested, skipped }   # forward + step-back + skip
interviewing  -> { applied, skipped }                # step-back + skip
skipped       -> { interested }                      # un-skip
```

Skip (`-> skipped`) is reachable from every tracker stage as well as triage, so a
job can be abandoned after being marked interested or once it is already in
process. `skipped -> interested` (un-skip) remains the only way back in.

Any `from_state` not listed (`new`, `filtered_out`) has **no** outgoing board edges.
Any `(from, to)` pair not present above is **illegal**, including every self-edge
(`x -> x`) and every edge whose target is `scored`, `new`, or `filtered_out`.

### C-SM1 — Legal edges (each MUST be accepted)

| From | To | Trigger (UI) |
|---|---|---|
| `scored` | `interested` | Triage: Interested |
| `scored` | `skipped` | Triage: Skip |
| `interested` | `applied` | Tracker: Mark Applied |
| `applied` | `interviewing` | Tracker: Mark Interviewing |
| `skipped` | `interested` | Correction: Un-skip |
| `applied` | `interested` | Correction: step back |
| `interviewing` | `applied` | Correction: step back |
| `interested` | `skipped` | Tracker: Skip |
| `applied` | `skipped` | Tracker: Skip |
| `interviewing` | `skipped` | Tracker: Skip |

### C-SM2 — Illegal edges (each MUST be rejected, state unchanged)

Representative cases that MUST be tested:

- `scored -> interviewing` (skips stages)
- `skipped -> interviewing` (skips stages)
- `interested -> scored`, `applied -> scored` (re-entering the triage inbox)
- `interviewing -> new`, `scored -> filtered_out` (targeting a pipeline-owned state)
- `interested -> interested` (self-edge / no-op)
- `new -> interested`, `filtered_out -> interested` (source is a pipeline-owned state
  the board never acts on)

### C-SM3 — Inbox-return invariant

No legal edge targets `scored` (or `new`). Therefore any job that has been triaged
can never re-enter the triage inbox through the board, and (with the existing
`touch_last_seen` leaving `state` untouched) a later re-scoring run cannot reset it
either. This is the guarantee behind spec FR-003 / SC-003.

## `set_state` — store write contract

Signature (conceptual; final Python signature decided in implementation):

```text
set_state(job_id: str, to_state: str, path: Path | None = None) -> bool
```

### C-SS1 — Validation before write
`set_state` MUST look up the job's current `state` and confirm `(current, to_state)`
is a legal edge (per the graph above) **before** any write.

### C-SS2 — Legal transition applies atomically
On a legal edge for an existing job, `set_state` MUST update `state = to_state` and
refresh `updated_at` in a single atomic statement, and MUST leave `first_seen`,
`last_seen`, `alerted_at`, `score`, `breakdown`, `matched_skills`, `reason`, and all
content columns unchanged. Returns `True`.

### C-SS3 — Illegal transition is rejected with no write
On an illegal edge for an existing job, `set_state` MUST make **no** write and MUST
signal rejection distinctly from "job not found" (e.g. raise a domain
`IllegalTransition`-style error, or return a typed rejection) so the caller can
respond with a client error without the state changing.

### C-SS4 — Missing job is a no-op
If `job_id` does not exist, `set_state` MUST write nothing and return `False`
(distinct from an illegal-transition rejection).

### C-SS5 — Idempotency / concurrency
`set_state` reads the current state and writes conditioned on it in one connection;
if the job's state changed between load and write (e.g. a concurrent pipeline
re-score), the operation MUST NOT corrupt the record — it either applies against the
current state (if still legal) or is rejected/no-ops, never producing an
inconsistent row (spec edge case "concurrent/stale view").

## Test expectations (Constitution VII — written first)

- One passing test per legal edge in C-SM1 (state actually changes to the target).
- One rejecting test per representative illegal edge in C-SM2 (state **unchanged**,
  rejection signalled, no write).
- `set_state` on a missing id returns `False` and writes nothing (C-SS4).
- A legal `set_state` leaves score/breakdown/matched_skills/reason/first_seen/
  alerted_at untouched and advances only `state` + `updated_at` (C-SS2).
- The inbox-return invariant (C-SM3): no legal edge in the map targets `scored` or
  `new` (assertable directly over the adjacency map).
