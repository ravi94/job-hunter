# Feature Specification: Triage & Tracker Board

**Feature Branch**: `005-triage-tracker-board`

**Created**: 2026-07-18

**Status**: Draft

**Input**: User description: "M5 — FastAPI triage/tracker board. A mobile-first, self-hosted web board (the final v1 spine milestone) that lets me triage and track the ranked jobs produced by the discover→score→orchestrate pipeline. Triage: swipe/move a New job into Interested or Skip. Tracker: move Interested jobs through Applied → Interviewing. Each card shows the job's score, why-matched (matched skills + optional re-rank reason), and the apply link. Reads from and writes state transitions back to the existing SQLite jobs store (schema v2) — no new scheduler, manual run only, all state stays local."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Triage the ranked shortlist (Priority: P1)

As the job seeker, after a pipeline run has scored new roles, I open the board on
my phone and work through the freshly-scored jobs one at a time — highest-scoring
first — deciding for each whether it's worth pursuing (**Interested**) or not
(**Skip**). Each decision immediately removes the job from the triage queue and
records my choice, so the next time I open the board I pick up where I left off
without re-seeing roles I've already judged.

**Why this priority**: Triage is the core value of the whole spine — it's the
moment the ranked shortlist turns into a human decision. Without it, the pipeline
produces a list nobody acts on. It is the minimum viable slice: a board that only
did triage, showing nothing else, would already be useful the day it ships.

**Independent Test**: Seed the store with several scored jobs, open the triage
view, mark some Interested and some Skip, and confirm each disappears from the
queue and its recorded decision survives a page reload — all without the tracker
view existing yet.

**Acceptance Scenarios**:

1. **Given** the store holds several scored-but-not-yet-triaged jobs, **When** I
   open the triage view, **Then** I see one card per such job, ordered highest
   score first, and no already-triaged or filtered-out jobs appear.
2. **Given** I am looking at a triage card, **When** I mark it Interested,
   **Then** the job moves out of the triage queue and appears in the Interested
   stage of the tracker, and reloading the board does not show it in triage again.
3. **Given** I am looking at a triage card, **When** I mark it Skip, **Then** the
   job leaves the triage queue, is not shown again on reload, and never appears in
   the tracker.
4. **Given** the triage queue is empty (nothing new to judge), **When** I open the
   triage view, **Then** I see a clear empty state rather than an error or a blank
   page.

---

### User Story 2 - See why a role ranked where it did (Priority: P2)

As the job seeker, for any job on the board I can see *why* it's there: its overall
score, the factors that contributed (the component breakdown and the skills that
matched my profile), any re-rank reason from the optional LLM pass, and a direct
link to apply. This lets me trust the ranking and make a fast, informed triage
call instead of reacting to an opaque number.

**Why this priority**: Explainability is a non-negotiable project principle — the
board must never surface a bare score. It rides on top of triage (P1): triage is
usable without the full breakdown visible, but the breakdown is what makes each
decision trustworthy, so it's the immediate next slice.

**Independent Test**: Open a card for a scored job and confirm it shows the overall
score, the component breakdown, the matched skills, the re-rank reason when one
exists (and gracefully omits it when none does), and a working apply link — verified
against the values persisted for that job.

**Acceptance Scenarios**:

1. **Given** a scored job with a persisted breakdown and matched skills, **When**
   I view its card, **Then** I see the overall score, its contributing components,
   and the matched skills.
2. **Given** a job that went through the optional re-rank pass and has a re-rank
   reason, **When** I view its card, **Then** the reason is shown; **Given** a job
   with no re-rank reason, **When** I view its card, **Then** the card renders
   cleanly with the reason simply absent.
3. **Given** any job on the board, **When** I tap its apply link, **Then** it opens
   the original posting's apply URL.
4. **Given** a proxy-derived signal (e.g. work-life-balance inferred from company
   type), **When** it is shown, **Then** it is presented honestly as inferred, not
   as a directly measured value.

---

### User Story 3 - Track applications through to interviewing (Priority: P3)

As the job seeker, the roles I marked Interested show up on a tracker where I move
each one forward as my real-world progress happens: **Interested → Applied →
Interviewing**. The board groups roles by their current stage so I can see at a
glance what I still need to apply to versus what's already in flight, grouped by
work mode and location so I can reason about them the way I actually think about my
search.

**Why this priority**: Tracking is what makes this a copilot rather than a matcher,
but it only has value once triage (P1) is feeding it. It's the last slice of the v1
spine and can ship after triage and explainability are proven.

**Independent Test**: With jobs already in the Interested stage, open the tracker,
advance one to Applied and another to Interviewing, and confirm each appears under
its new stage on reload and the stage counts update accordingly.

**Acceptance Scenarios**:

1. **Given** jobs in the Interested stage, **When** I open the tracker, **Then** I
   see them grouped by stage (Interested / Applied / Interviewing) with each role's
   score and key details.
2. **Given** a role in Interested, **When** I mark it Applied, **Then** it moves to
   the Applied stage and the move persists across reloads.
3. **Given** a role in Applied, **When** I mark it Interviewing, **Then** it moves
   to the Interviewing stage and the move persists.
4. **Given** roles across several stages, **When** I view the tracker, **Then** they
   are grouped by work mode and location within the view so I can scan by how I
   search.

---

### Edge Cases

- **Concurrent/stale view**: If I act on a card whose underlying job was changed by
  a pipeline run since the page loaded (e.g. re-scored), the transition applies to
  the job's current record without corrupting it, and the board reflects the current
  truth on reload.
- **Invalid transition**: An attempt to move a job along a path the workflow doesn't
  allow (e.g. Skip → Interviewing) is rejected rather than silently applied, and the
  board state is unaffected.
- **Empty store / no scored jobs**: Both triage and tracker views render meaningful
  empty states, never an error.
- **Missing card details**: A job missing an apply URL, a breakdown, or matched
  skills still renders — the absent piece is omitted, and the rest of the card is
  intact.
- **Backward correction**: The user changing their mind (e.g. moving an Applied role
  back to Interested, or un-skipping) is handled per the defined transition rules
  (see Assumptions) rather than being an error.
- **Re-triage protection**: A job the user already triaged is never re-shown in the
  triage queue on a later pipeline run, even if that run re-scored it.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The board MUST present a triage view listing every job that has been
  scored but not yet triaged, ordered by descending score.
- **FR-002**: From the triage view, the user MUST be able to move a job to
  **Interested** or **Skip**, and each action MUST persist the resulting state to
  the jobs store immediately.
- **FR-003**: A job that has been triaged (Interested or Skipped) MUST NOT reappear
  in the triage queue on subsequent views or after later pipeline runs.
- **FR-004**: The board MUST present a tracker view of jobs the user marked
  Interested, grouped by stage across **Interested → Applied → Interviewing**.
- **FR-005**: From the tracker, the user MUST be able to advance a job to the next
  stage, and each transition MUST persist to the jobs store.
- **FR-006**: The system MUST reject transitions that are not part of the defined
  workflow, leaving the job's state unchanged.
- **FR-007**: Every job card MUST display the job's overall score, its component
  breakdown, and the skills that matched the user's profile.
- **FR-008**: When a job has a re-rank reason, the card MUST display it; when it does
  not, the card MUST render correctly with the reason absent.
- **FR-009**: The system MUST NOT surface a bare score with no explanation, and MUST
  present proxy-derived signals honestly as inferred rather than measured.
- **FR-010**: Every job card MUST provide a direct link to the original posting's
  apply URL when one exists.
- **FR-011**: The tracker MUST group roles by work mode and location within the view.
- **FR-012**: All views MUST render a clear empty state when there are no jobs to
  show, rather than an error or blank page.
- **FR-013**: The board MUST read from and write to the existing SQLite jobs store as
  the single source of truth; all state transitions MUST go through the store, and no
  job data may be duplicated into a separate persistence layer.
- **FR-014**: The board MUST NOT trigger, schedule, or perform any discovery,
  scoring, or LLM/network work; it is a read-and-triage surface over already-produced
  results, and pipeline runs remain a separate manual action.
- **FR-015**: The board MUST be usable on a mobile-sized screen (primary form factor)
  as well as desktop.
- **FR-016**: All job, score, and tracking data displayed and modified by the board
  MUST stay on the local machine; the board MUST NOT transmit it to any third party.
- **FR-017**: The board MUST reflect the current persisted truth on reload, so that
  changes from a pipeline run (new scored jobs, re-scores) appear without any manual
  reconciliation in the UI.
- **FR-018**: Board actions and any failures MUST be observable: each action MUST be
  logged with the run/correlation id scheme used elsewhere, recording metadata only
  (job id, transition) and never resume, preferences, or profile payloads; errors
  MUST surface via the existing error-notification channel.

### Key Entities *(include if feature involves data)*

- **Job (existing record)**: A discovered, normalized, and scored role in the SQLite
  store. Relevant attributes for the board: identity, title, company, location, city,
  country, work mode, apply URL, overall score, component breakdown, matched skills,
  re-rank reason, and current state. The board reads these and mutates only the state.
- **Board state (extension of the job's existing `state`)**: The lifecycle position a
  job occupies from the user's perspective. Before the board, the pipeline leaves a
  job in one of `new` / `filtered_out` / `scored`. The board adds the human-decision
  states — **interested**, **skipped**, **applied**, **interviewing** — layered onto
  the same `state` field. The triage queue is the set of jobs still in the
  post-scoring, pre-decision state.
- **Transition**: A user-initiated, workflow-constrained change of a job's state
  (e.g. scored→interested, scored→skipped, interested→applied, applied→interviewing).
  Transitions are the only writes the board makes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can triage a freshly-scored shortlist — deciding Interested or
  Skip on each job — entirely from a phone, with no command-line step.
- **SC-002**: Each triage or tracker decision is reflected as the persisted truth and
  survives a page reload and app restart with 100% fidelity (no lost or reverted
  decisions).
- **SC-003**: A triaged job never reappears in the triage queue, including after a
  later pipeline run re-scores it — verified across at least one re-run.
- **SC-004**: Every job card shows an explanation (score plus breakdown and matched
  skills) — zero cards display a bare number with no supporting detail.
- **SC-005**: A user can carry a role through the full lifecycle (triage → Interested
  → Applied → Interviewing) and, at any point, see at a glance which stage every
  tracked role is in.
- **SC-006**: The board performs no discovery, scoring, or external network calls —
  verified by observing that opening and using the board produces no such activity.
- **SC-007**: All displayed and modified data remains on the local machine — no job,
  score, or tracking data leaves the device as a result of using the board.
- **SC-008**: The board loads and responds to a triage/tracker action quickly enough
  to feel immediate on a phone (interactions complete in about a second or less under
  a realistic local shortlist).

## Assumptions

- **Triage inbox = scored jobs**: The triage queue is defined as jobs currently in
  the post-scoring state (`scored`) that have not yet received a human decision;
  `new` (undiscovered-through-scoring) and `filtered_out` jobs are not shown on the
  board.
- **Single local user, no auth**: This is a personal, single-user tool running on the
  user's own machine; it assumes one trusted user and does not implement accounts,
  login, or multi-user permissions in v1. Access is over the local machine/network.
- **State field reuse**: The human-decision states are stored in the job's existing
  `state` field rather than a new column, keeping SQLite the single source of truth
  and requiring no schema change beyond the already-shipped v2 schema.
- **Forward-oriented workflow with limited correction**: The primary flow is forward
  (scored → interested/skipped; interested → applied → interviewing). The user may
  correct a mistaken decision (e.g. move a role back a stage or un-skip); disallowed
  jumps (e.g. skipped → interviewing) are rejected. Exact allowed correction edges
  are a design detail for the plan, constrained by "never silently corrupt state."
- **No scheduler / manual runs**: Consistent with the constitution, the board never
  runs the pipeline; discovery/scoring continue to be triggered manually via the CLI,
  and the board simply reflects whatever the store currently holds.
- **Re-alerting unaffected**: The board does not change alerting behavior; the
  write-once alert stamp and "notify only on new above-threshold roles" rule are
  owned by the scoring/alert stage, not the board.
- **Existing observability reused**: The board threads the same run/correlation id,
  rotating-file logging, and ntfy-on-error mechanisms already established in earlier
  milestones rather than introducing a new observability stack.
