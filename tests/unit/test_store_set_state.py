"""T006 [Foundational] — unit tests for `set_state` (store/db.py), specs/005.

The single validated board write. A legal edge advances only `state` +
`updated_at` and leaves every other column — audit timestamps, score,
breakdown, matched_skills, reason, content — untouched (C-SS2). An illegal edge
makes no write and signals rejection distinctly from "not found" so the caller
can return a client error with the state unchanged (C-SS3). A missing `job_id`
writes nothing and returns `False` (C-SS4). Written first (Constitution VII) —
expected to fail until T007 implements `set_state`.
"""

from __future__ import annotations

import pytest

from jobhunter.store import db

# Uses the seeded `board_home` fixture (conftest.py): scoring:job-a/-b/-c are
# `scored`, scoring:job-filtered is `filtered_out`, discovery:job-new is `new`.


def test_legal_transition_advances_state_and_updated_at(board_home, monkeypatch):
    before = db.get_job("scoring:job-a")
    assert before["state"] == "scored"

    monkeypatch.setattr(db, "_now", lambda: "2026-07-20T00:00:00+00:00")
    result = db.set_state("scoring:job-a", "interested")

    after = db.get_job("scoring:job-a")
    assert result is True
    assert after["state"] == "interested"
    assert after["updated_at"] == "2026-07-20T00:00:00+00:00"
    assert after["updated_at"] != before["updated_at"]


def test_legal_transition_preserves_all_other_columns(board_home):
    before = db.get_job("scoring:job-a")

    db.set_state("scoring:job-a", "interested")

    after = db.get_job("scoring:job-a")
    for col in (
        "first_seen",
        "last_seen",
        "alerted_at",
        "score",
        "breakdown",
        "matched_skills",
        "reason",
        "title",
        "company",
        "description",
        "apply_url",
    ):
        assert after[col] == before[col], f"{col} must be untouched by set_state"


@pytest.mark.parametrize(
    ("job_id", "to_state"),
    [
        ("scoring:job-a", "interviewing"),  # scored -> interviewing skips stages
        ("scoring:job-a", "scored"),  # self-edge
        ("scoring:job-a", "filtered_out"),  # targets a pipeline-owned state
        ("discovery:job-new", "interested"),  # new is pipeline-owned, no board edge
        ("scoring:job-a", "bogus"),  # unknown target
    ],
)
def test_illegal_transition_is_rejected_with_no_write(board_home, job_id, to_state):
    before = db.get_job(job_id)

    with pytest.raises(db.IllegalTransition):
        db.set_state(job_id, to_state)

    after = db.get_job(job_id)
    assert after["state"] == before["state"]
    assert after["updated_at"] == before["updated_at"]


def test_missing_job_returns_false_and_writes_nothing(board_home):
    result = db.set_state("scoring:does-not-exist", "interested")

    assert result is False
    assert db.get_job("scoring:does-not-exist") is None


def test_missing_job_does_not_raise_illegal_transition(board_home):
    """C-SS4 vs C-SS3 — not-found is `False`, distinct from an illegal edge."""
    try:
        result = db.set_state("scoring:does-not-exist", "interviewing")
    except db.IllegalTransition:
        pytest.fail("missing job must return False, not raise IllegalTransition")
    assert result is False
