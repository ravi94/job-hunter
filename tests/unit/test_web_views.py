"""T012 [US1] — unit tests for the triage inbox view-model (specs/005).

The inbox is exactly `state='scored'`, ordered highest score first with ties
broken by `id` for determinism, and it excludes everything that is not a live
triage decision — pipeline-owned `new`/`filtered_out` and already-triaged jobs
(data-model.md §4.2). An empty inbox is an empty list, never an error. Written
first (Constitution VII) — expected to fail until T014 implements the
view-model.
"""

from __future__ import annotations

import json

from jobhunter.store import db
from jobhunter.web import views


def _seed_scored(job_id: str, score: float) -> None:
    """Add one more `scored` job with a valid breakdown/matched_skills blob."""
    db.upsert_job(
        {
            "id": job_id,
            "title": "Extra Role",
            "company": "Tie Co",
            "work_mode": "remote",
            "score": score,
            "breakdown": json.dumps(
                {"overall": score, "components": {}, "computed_at": "2026-07-18T00:00:00+00:00"}
            ),
            "matched_skills": json.dumps([]),
            "state": "scored",
        }
    )


def test_inbox_returns_scored_ordered_by_score_desc(board_home):
    cards = views.triage_inbox()

    # Fixture: job-a 0.91, job-b 0.78, job-c 0.64 — all `scored`.
    assert [c.id for c in cards] == ["scoring:job-a", "scoring:job-b", "scoring:job-c"]
    assert all(c.state == "scored" for c in cards)


def test_inbox_excludes_pipeline_owned_states(board_home):
    ids = {c.id for c in views.triage_inbox()}

    assert "scoring:job-filtered" not in ids  # filtered_out
    assert "discovery:job-new" not in ids  # new


def test_inbox_excludes_already_triaged_jobs(board_home):
    db.set_state("scoring:job-a", "interested")

    ids = {c.id for c in views.triage_inbox()}

    assert "scoring:job-a" not in ids  # left the inbox, never returns (FR-003)


def test_inbox_breaks_score_ties_by_id(board_home):
    _seed_scored("scoring:tie-b", 0.50)
    _seed_scored("scoring:tie-a", 0.50)

    tied = [c.id for c in views.triage_inbox() if c.score == 0.50]

    assert tied == ["scoring:tie-a", "scoring:tie-b"]


def test_inbox_is_empty_list_when_nothing_scored(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    db.init_db()

    assert views.triage_inbox() == []


# --- T018 [US2] — the per-card explanation view-model (data-model.md §4.1) ---


def _cards_by_id(cards) -> dict:
    return {c.id: c for c in cards}


def test_card_always_carries_score_components_and_matched_skills(board_home):
    card = _cards_by_id(views.triage_inbox())["scoring:job-a"]

    assert card.score == 0.91
    # breakdown JSON parsed into display components (never a bare score)...
    names = {comp.name for comp in card.components}
    assert {"comp", "skills", "wlb"} <= names
    # ...and matched_skills parsed to the literal skill hits.
    assert list(card.matched_skills) == ["python", "postgresql", "aws"]


def test_card_flags_proxy_derived_component_as_inferred(board_home):
    card = _cards_by_id(views.triage_inbox())["scoring:job-a"]
    by_name = {comp.name: comp for comp in card.components}

    # `wlb` is inferred from company type (a proxy signal), not measured (FR-009).
    assert by_name["wlb"].inferred is True
    assert by_name["comp"].inferred is False
    assert by_name["skills"].inferred is False


def test_card_rerank_reason_present_only_when_reason_set(board_home):
    cards = _cards_by_id(views.triage_inbox())

    # job-a has a re-rank reason; job-b/job-c do not.
    assert cards["scoring:job-a"].rerank_reason == (
        "Re-ranked up: strong comp and a remote-first team."
    )
    assert cards["scoring:job-b"].rerank_reason is None  # not "" — absent, not noise
    assert cards["scoring:job-c"].rerank_reason is None


def test_card_apply_url_carried_only_when_present(board_home):
    cards = _cards_by_id(views.triage_inbox())

    assert cards["scoring:job-a"].apply_url == "https://example.com/jobs/a"
    assert cards["scoring:job-b"].apply_url is None  # fixture omits it


def test_card_tolerates_missing_or_blank_breakdown(board_home):
    db.upsert_job(
        {
            "id": "scoring:job-nobreakdown",
            "title": "Sparse Role",
            "company": "Minimal Co",
            "score": 0.55,
            "state": "scored",
            # no breakdown, no matched_skills, no reason, no apply_url
        }
    )

    card = _cards_by_id(views.triage_inbox())["scoring:job-nobreakdown"]

    assert card.components == ()  # degrades to no components, not an error
    assert card.matched_skills == ()
    assert card.rerank_reason is None
    assert card.apply_url is None


# --- T022 [US3] — the tracker view-model (data-model.md §4.3, FR-011) ---


def _seed_tracked(
    job_id: str, state: str, *, work_mode: str = "remote", location: str = "Remote"
) -> None:
    """Seed one job directly into a tracker stage (bypassing the transition graph)."""
    db.upsert_job(
        {
            "id": job_id,
            "title": "Tracked Role",
            "company": "Track Co",
            "work_mode": work_mode,
            "location": location,
            "score": 0.70,
            "breakdown": json.dumps(
                {"overall": 0.70, "components": {}, "computed_at": "2026-07-18T00:00:00+00:00"}
            ),
            "matched_skills": json.dumps([]),
            "state": state,
        }
    )


def test_tracker_returns_three_stages_in_fixed_order(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    db.init_db()
    _seed_tracked("t:interested", "interested")
    _seed_tracked("t:applied", "applied")
    _seed_tracked("t:interviewing", "interviewing")

    stages = views.tracker_board()

    assert [s.name for s in stages] == ["interested", "applied", "interviewing"]
    assert [s.count for s in stages] == [1, 1, 1]


def test_tracker_excludes_scored_and_skipped(board_home):
    # board_home has scored jobs; add a skipped one too.
    db.set_state("scoring:job-b", "skipped")

    stages = views.tracker_board()
    all_ids = {c.id for s in stages for g in s.groups for c in g.cards}

    assert all_ids == set()  # nothing tracked yet — scored/skipped never appear
    assert [s.count for s in stages] == [0, 0, 0]


def test_tracker_subgroups_by_work_mode_and_location(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    db.init_db()
    _seed_tracked("t:rem1", "interested", work_mode="remote", location="Remote")
    _seed_tracked("t:rem2", "interested", work_mode="remote", location="Remote")
    _seed_tracked("t:hyd", "interested", work_mode="hybrid", location="Hyderabad, India")

    interested = views.tracker_board()[0]

    assert interested.count == 3
    # Two distinct (work_mode, location) sub-groups: 2 remote + 1 hybrid.
    sizes = sorted(len(g.cards) for g in interested.groups)
    assert sizes == [1, 2]


def test_tracker_empty_stages_yield_empty_groups(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    db.init_db()
    _seed_tracked("t:only", "applied")

    stages = {s.name: s for s in views.tracker_board()}

    assert stages["interested"].count == 0
    assert stages["interested"].groups == ()
    assert stages["applied"].count == 1
    assert stages["interviewing"].groups == ()
