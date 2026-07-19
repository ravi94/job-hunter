"""T004 [Foundational] — the board's allowed-transition graph (specs/005).

Exercises `web.transitions` directly against the state-machine contract
(contracts/state_machine.md): every legal edge in C-SM1 is accepted, every
representative illegal edge in C-SM2 is rejected, and the inbox-return
invariant C-SM3 holds over the adjacency map itself. The graph is the single
source of truth for legality shared by `set_state` and the web layer, so it is
tested in isolation before either consumer exists.
"""

from __future__ import annotations

import pytest

from jobhunter.web import transitions

# C-SM1 — every legal edge (from, to). MUST be accepted.
LEGAL_EDGES = [
    ("scored", "interested"),
    ("scored", "skipped"),
    ("interested", "applied"),
    ("applied", "interviewing"),
    ("skipped", "interested"),
    ("applied", "interested"),
    ("interviewing", "applied"),
    # Skip is reachable from every tracker stage, not just triage.
    ("interested", "skipped"),
    ("applied", "skipped"),
    ("interviewing", "skipped"),
]

# C-SM2 — representative illegal edges. Each MUST be rejected, state unchanged.
ILLEGAL_EDGES = [
    ("scored", "interviewing"),  # skips stages
    ("skipped", "interviewing"),  # skips stages
    ("interested", "scored"),  # re-entering the triage inbox
    ("applied", "scored"),  # re-entering the triage inbox
    ("interviewing", "new"),  # targeting a pipeline-owned state
    ("scored", "filtered_out"),  # targeting a pipeline-owned state
    ("interested", "interested"),  # self-edge / no-op
    ("new", "interested"),  # source is a pipeline-owned state
    ("filtered_out", "interested"),  # source is a pipeline-owned state
]


@pytest.mark.parametrize(("from_state", "to_state"), LEGAL_EDGES)
def test_legal_edge_is_accepted(from_state: str, to_state: str) -> None:
    assert transitions.is_legal(from_state, to_state) is True


@pytest.mark.parametrize(("from_state", "to_state"), ILLEGAL_EDGES)
def test_illegal_edge_is_rejected(from_state: str, to_state: str) -> None:
    assert transitions.is_legal(from_state, to_state) is False


def test_unknown_states_are_illegal() -> None:
    """A `to_state` outside the lifecycle is never legal (guards bad form input)."""
    assert transitions.is_legal("scored", "bogus") is False
    assert transitions.is_legal("bogus", "interested") is False


def test_pipeline_owned_sources_have_no_outgoing_edges() -> None:
    """`new` and `filtered_out` are pipeline-owned: the board never advances them."""
    for source in ("new", "filtered_out"):
        assert transitions.allowed_targets(source) == frozenset()


def test_inbox_return_invariant_no_legal_edge_targets_scored_or_new() -> None:
    """C-SM3 — nothing the board does can push a job back into the inbox/pipeline."""
    for targets in transitions.ADJACENCY.values():
        assert "scored" not in targets
        assert "new" not in targets
        assert "filtered_out" not in targets
