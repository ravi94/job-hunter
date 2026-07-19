"""T013 [US1] — integration tests for the triage HTTP surface (specs/005).

Drives the FastAPI app over the seeded fixture store with `TestClient`
(contracts/http.md C-H1/C-H3). `GET /triage` lists the scored jobs in
descending-score order; a legal transition is post/redirect/get — 303 back to
`/triage`, and the job is gone from the inbox on the next GET; an illegal
`to_state` is rejected 400/409 with the state unchanged; an unknown id is 404
with nothing written; and an empty store renders a 200 empty state, not an
error. Written first (Constitution VII) — expected to fail until T015/T016
implement the handlers.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from jobhunter.store import db
from jobhunter.web.app import create_app


@pytest.fixture
def client(board_home) -> TestClient:
    """A TestClient over an app backed by the seeded board store."""
    return TestClient(create_app())


@pytest.fixture
def empty_client(monkeypatch, tmp_path) -> TestClient:
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    db.init_db()
    return TestClient(create_app())


def test_get_triage_lists_scored_in_descending_score_order(client):
    resp = client.get("/triage")

    assert resp.status_code == 200
    body = resp.text
    # All three scored jobs are present...
    for company in ("Northwind Systems", "Acme Corp", "BuildStack Technologies"):
        assert company in body
    # ...highest score first (job-a 0.91 before job-b 0.78 before job-c 0.64).
    assert body.index("Northwind Systems") < body.index("Acme Corp") < body.index(
        "BuildStack Technologies"
    )
    # Triaged/pipeline states never appear in the inbox.
    assert "Legacy Web Co" not in body  # filtered_out
    assert "Freshly Seen Inc" not in body  # new


def test_interested_transition_is_prg_and_leaves_inbox(client):
    resp = client.post(
        "/jobs/transition",
        data={"job_id": "scoring:job-a", "to_state": "interested"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/triage"
    assert db.get_job("scoring:job-a")["state"] == "interested"
    # Next GET no longer shows it (PRG round-trip).
    assert "Northwind Systems" not in client.get("/triage").text


def test_skipped_transition_excludes_thereafter(client):
    resp = client.post(
        "/jobs/transition",
        data={"job_id": "scoring:job-b", "to_state": "skipped"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert db.get_job("scoring:job-b")["state"] == "skipped"
    assert "Acme Corp" not in client.get("/triage").text


def test_illegal_transition_is_rejected_state_unchanged(client):
    resp = client.post(
        "/jobs/transition",
        # scored -> interviewing skips stages
        data={"job_id": "scoring:job-a", "to_state": "interviewing"},
        follow_redirects=False,
    )

    assert resp.status_code in (400, 409)
    assert db.get_job("scoring:job-a")["state"] == "scored"  # unchanged


def test_bad_to_state_is_rejected(client):
    resp = client.post(
        "/jobs/transition",
        data={"job_id": "scoring:job-a", "to_state": "bogus"},
        follow_redirects=False,
    )

    assert resp.status_code == 400
    assert db.get_job("scoring:job-a")["state"] == "scored"


def test_unknown_job_is_404_and_writes_nothing(client):
    resp = client.post(
        "/jobs/transition",
        data={"job_id": "scoring:does-not-exist", "to_state": "interested"},
        follow_redirects=False,
    )

    assert resp.status_code == 404
    assert db.get_job("scoring:does-not-exist") is None


def test_transition_works_for_job_id_containing_a_slash(client):
    """Regression: ids are `title|company|city` free-form text and titles like
    "Staff / Sr. Staff" put a `/` in the id. The id travels in the form body, so
    a slash no longer splits the URL path and truncates the route to a 404."""
    slash_id = "staff / sr. staff, backend engineer|netskope|bengaluru"
    db.upsert_job(
        {
            "id": slash_id,
            "source": "adzuna",
            "title": "Staff / Sr. Staff, Backend Engineer",
            "company": "Netskope",
            "location": "Bengaluru, India",
            "work_mode": "hybrid",
            "score": 0.70,
            "breakdown": None,
            "matched_skills": None,
            "state": "scored",
        }
    )

    resp = client.post(
        "/jobs/transition",
        data={"job_id": slash_id, "to_state": "interested"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/triage"
    assert db.get_job(slash_id)["state"] == "interested"


def test_missing_job_id_is_rejected(client):
    resp = client.post(
        "/jobs/transition",
        data={"to_state": "interested"},  # no job_id
        follow_redirects=False,
    )

    assert resp.status_code == 400


def test_empty_store_renders_empty_state_not_error(empty_client):
    resp = empty_client.get("/triage")

    assert resp.status_code == 200
    # An explicit empty state, not a server error (FR-012).
    assert "nothing" in resp.text.lower() or "no jobs" in resp.text.lower()


# --- T019 [US2] — the full explanation is rendered on every card (C-H, §4.1) ---


def test_card_shows_breakdown_and_matched_skills_not_a_bare_score(client):
    body = client.get("/triage").text

    # The explanation is always shown: component names + matched skills.
    for component in ("comp", "skills", "wlb"):
        assert component in body
    for skill in ("python", "postgresql", "aws"):
        assert skill in body


def test_card_labels_inferred_proxy_signals(client):
    body = client.get("/triage").text

    # Proxy-derived components are labelled, not passed off as measured (FR-009).
    assert "inferred" in body.lower()


def test_rerank_reason_shown_when_present_and_omitted_cleanly_otherwise(client):
    body = client.get("/triage").text

    # job-a has a reason and it renders...
    assert "Re-ranked up: strong comp and a remote-first team." in body
    # ...job-b has none and still renders its card intact (no error, no crash).
    assert "Acme Corp" in body


def test_card_missing_apply_url_still_renders(client):
    body = client.get("/triage").text

    # job-a's apply link is present; job-b (no apply_url) still renders its card.
    assert "https://example.com/jobs/a" in body
    assert "Acme Corp" in body  # the apply-less card is intact


# --- T023 [US3] — the tracker HTTP surface (C-H2/C-H3, state_machine C-SM1/2) ---


def _advance(client, job_id: str, to_state: str):
    return client.post(
        "/jobs/transition",
        data={"job_id": job_id, "to_state": to_state, "origin": "tracker"},
        follow_redirects=False,
    )


def test_get_tracker_renders_three_stages_without_scored_or_skipped(client):
    # Move one job into the tracker and skip another.
    db.set_state("scoring:job-a", "interested")
    db.set_state("scoring:job-b", "skipped")

    resp = client.get("/tracker")

    assert resp.status_code == 200
    body = resp.text
    for stage in ("Interested", "Applied", "Interviewing"):
        assert stage in body
    assert "Northwind Systems" in body  # the interested job appears
    assert "Acme Corp" not in body  # skipped never appears
    assert "BuildStack Technologies" not in body  # still scored, not tracked


def test_tracker_forward_advances_persist_and_redirect(client):
    db.set_state("scoring:job-a", "interested")

    r1 = _advance(client, "scoring:job-a", "applied")
    assert r1.status_code == 303
    assert r1.headers["location"] == "/tracker"
    assert db.get_job("scoring:job-a")["state"] == "applied"

    r2 = _advance(client, "scoring:job-a", "interviewing")
    assert r2.status_code == 303
    assert r2.headers["location"] == "/tracker"
    assert db.get_job("scoring:job-a")["state"] == "interviewing"


def test_tracker_step_back_correction_is_accepted(client):
    db.set_state("scoring:job-a", "interested")
    db.set_state("scoring:job-a", "applied")

    resp = _advance(client, "scoring:job-a", "interested")  # step back

    assert resp.status_code == 303
    assert db.get_job("scoring:job-a")["state"] == "interested"


@pytest.mark.parametrize("stage", ["interested", "applied", "interviewing"])
def test_tracker_stage_can_skip_from_any_stage(client, stage):
    # Walk the job up to `stage`, then skip it straight out of the tracker.
    ladder = ["interested", "applied", "interviewing"]
    for target in ladder[: ladder.index(stage) + 1]:
        db.set_state("scoring:job-a", target)
    assert db.get_job("scoring:job-a")["state"] == stage

    resp = _advance(client, "scoring:job-a", "skipped")

    assert resp.status_code == 303
    assert resp.headers["location"] == "/tracker"
    assert db.get_job("scoring:job-a")["state"] == "skipped"


def test_tracker_renders_skip_button_on_cards(client):
    db.set_state("scoring:job-a", "interested")

    body = client.get("/tracker").text

    assert 'value="skipped"' in body  # the Skip form posts to /jobs/transition
    assert ">Skip<" in body


def test_tracker_stage_skip_is_rejected_state_unchanged(client):
    # scored -> interviewing skips stages.
    resp = _advance(client, "scoring:job-a", "interviewing")
    assert resp.status_code in (400, 409)
    assert db.get_job("scoring:job-a")["state"] == "scored"

    # skipped -> interviewing skips stages too.
    db.set_state("scoring:job-b", "skipped")
    resp2 = _advance(client, "scoring:job-b", "interviewing")
    assert resp2.status_code in (400, 409)
    assert db.get_job("scoring:job-b")["state"] == "skipped"
