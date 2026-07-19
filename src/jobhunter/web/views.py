"""T014 [US1] — read view-models the board renders (specs/005, data-model.md §4).

Per-request, in-memory projections over the existing store; nothing here is
persisted. This module owns the queries and ordering; the per-card explanation
enrichment (parsed breakdown, inferred flags, optional reason/apply link) is
layered on in US2 (T020). The triage inbox is exactly `state='scored'`, highest
score first, ties broken by `id` for a deterministic order (data-model.md §4.2).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from jobhunter.store import db
from jobhunter.web import transitions

# The tracker's stages, in the fixed display order Interested → Applied →
# Interviewing (data-model.md §4.3). `skipped` is a decision state, not a
# tracker stage, so it appears in neither view.
_TRACKER_STAGES: tuple[str, ...] = ("interested", "applied", "interviewing")
_STAGE_LABELS = {
    "interested": "Interested",
    "applied": "Applied",
    "interviewing": "Interviewing",
}
# The single forward (advancement) edge out of each tracker stage; used only to
# render the primary action vs. the correction (step-back) actions. The set of
# *legal* moves still comes solely from `transitions` — this never widens it.
_FORWARD_EDGE = {"interested": "applied", "applied": "interviewing"}


@dataclass(frozen=True)
class ScoreComponent:
    """One weighted contribution to a job's overall score, for display.

    `inferred` marks a proxy-derived signal (e.g. work-life balance guessed from
    company type) so the card can label it as inferred rather than measured
    (FR-009 / Constitution V) — a bare number is never shown without this context.
    """

    name: str
    value: float | None
    weight: float | None
    inferred: bool


@dataclass(frozen=True)
class BoardCard:
    """The per-job view-model shared by the triage and tracker views.

    Every card carries the full explanation — score + parsed component breakdown
    + matched skills — so the UI never surfaces a bare score (FR-007). The
    re-rank reason and apply link are optional and carried only when present, so
    their absence renders cleanly (data-model.md §4.1).
    """

    id: str
    title: str | None
    company: str | None
    location: str | None
    city: str | None
    country: str | None
    work_mode: str | None
    score: float | None
    state: str
    components: tuple[ScoreComponent, ...]
    matched_skills: tuple[str, ...]
    rerank_reason: str | None
    apply_url: str | None


def _parse_components(raw: str | None) -> tuple[ScoreComponent, ...]:
    """Parse a stored `breakdown` JSON blob into display components.

    Degrades to no components on a null/blank/malformed blob rather than
    erroring — a sparse row still renders a clean card (spec edge case).
    """
    if not raw:
        return ()
    try:
        parsed = json.loads(raw)
        components = parsed.get("components", {})
    except (json.JSONDecodeError, AttributeError):
        return ()
    return tuple(
        ScoreComponent(
            name=name,
            value=spec.get("value"),
            weight=spec.get("weight"),
            inferred=bool(spec.get("inferred", False)),
        )
        for name, spec in components.items()
    )


def _parse_skills(raw: str | None) -> tuple[str, ...]:
    """Parse a stored `matched_skills` JSON list; empty on null/malformed."""
    if not raw:
        return ()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return ()
    return tuple(str(skill) for skill in parsed) if isinstance(parsed, list) else ()


def _to_card(row: dict) -> BoardCard:
    reason = row.get("reason")
    apply_url = row.get("apply_url")
    return BoardCard(
        id=row["id"],
        title=row.get("title"),
        company=row.get("company"),
        location=row.get("location"),
        city=row.get("city"),
        country=row.get("country"),
        work_mode=row.get("work_mode"),
        score=row.get("score"),
        state=row["state"],
        components=_parse_components(row.get("breakdown")),
        matched_skills=_parse_skills(row.get("matched_skills")),
        # Optional fields: carried only when actually present, so a missing
        # value is None (absent) rather than "" noise the template must special-case.
        rerank_reason=reason or None,
        apply_url=apply_url or None,
    )


def triage_inbox(path: Path | None = None) -> list[BoardCard]:
    """The scored inbox: `state='scored'`, descending score, ties by id (§4.2).

    Excludes everything that is not a live triage decision — pipeline-owned
    `new`/`filtered_out` never match the query, and a triaged job has already
    left `scored` and can never return (FR-003). An empty inbox is an empty list.
    """
    rows = db.list_jobs_by_state("scored", path)
    rows.sort(key=lambda r: (-(r["score"] or 0.0), r["id"]))
    return [_to_card(row) for row in rows]


@dataclass(frozen=True)
class TrackerSubGroup:
    """Cards within a stage that share a work mode / location (FR-011)."""

    label: str
    cards: tuple[BoardCard, ...]


@dataclass(frozen=True)
class TrackerStage:
    """One tracker column: a stage, its count, and its work-mode/location groups."""

    name: str
    label: str
    count: int
    groups: tuple[TrackerSubGroup, ...]


@dataclass(frozen=True)
class TrackerAction:
    """A button the tracker offers on a card: a legal move + how to present it."""

    to_state: str
    label: str
    primary: bool


def _group_label(card: BoardCard) -> str:
    """The work-mode/location bucket a card falls in (FR-011)."""
    parts = [part for part in (card.work_mode, card.location) if part]
    return " · ".join(parts) if parts else "Unspecified"


def _subgroup(cards: list[BoardCard]) -> tuple[TrackerSubGroup, ...]:
    """Group a stage's cards by work mode/location, deterministically ordered."""
    buckets: dict[str, list[BoardCard]] = {}
    for card in cards:
        buckets.setdefault(_group_label(card), []).append(card)
    return tuple(
        TrackerSubGroup(
            label=label,
            cards=tuple(sorted(buckets[label], key=lambda c: (-(c.score or 0.0), c.id))),
        )
        for label in sorted(buckets)
    )


def tracker_board(path: Path | None = None) -> list[TrackerStage]:
    """The tracker: the three stages in fixed order, each grouped + counted (§4.3).

    Queries `state IN ('interested','applied','interviewing')` a stage at a time;
    `scored`/`skipped`/pipeline states never match, so they appear in no stage. An
    empty stage yields a zero count and no groups (its explicit empty state).
    """
    stages: list[TrackerStage] = []
    for name in _TRACKER_STAGES:
        cards = [_to_card(row) for row in db.list_jobs_by_state(name, path)]
        stages.append(
            TrackerStage(
                name=name,
                label=_STAGE_LABELS[name],
                count=len(cards),
                groups=_subgroup(cards),
            )
        )
    return stages


def tracker_actions(state: str) -> tuple[TrackerAction, ...]:
    """The buttons a tracker card offers: forward move (primary) + skip + corrections.

    The set of moves is taken straight from the transition graph (the single
    source of legality) — this only decides which is the forward advancement,
    which is the Skip decision, and labels the rest as step-back corrections.
    `skipped` is reachable from every stage, so Skip appears on every card.
    """
    targets = transitions.allowed_targets(state)
    forward = _FORWARD_EDGE.get(state)
    actions: list[TrackerAction] = []
    if forward and forward in targets:
        actions.append(
            TrackerAction(to_state=forward, label=f"Mark {forward.capitalize()}", primary=True)
        )
    for target in sorted(t for t in targets if t != forward):
        # Skip is a decision (leave the tracker), not a step-back correction, so
        # it gets its own plain label instead of the "← Back to …" phrasing.
        label = "Skip" if target == "skipped" else f"← Back to {target.capitalize()}"
        actions.append(TrackerAction(to_state=target, label=label, primary=False))
    return tuple(actions)
