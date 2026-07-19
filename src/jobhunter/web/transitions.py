"""T005 [Foundational] — the board's allowed-transition graph (specs/005).

The single source of truth for lifecycle legality, shared by the store write
(`store.db.set_state`) and the web layer — neither duplicates the rules, both
consult :func:`is_legal`. Encodes contracts/state_machine.md exactly:

* ``scored``       -> ``interested`` / ``skipped``          (triage)
* ``interested``   -> ``applied``                           (advance)
* ``applied``      -> ``interviewing`` / ``interested``     (advance + step-back)
* ``interviewing`` -> ``applied``                           (step-back)
* ``skipped``      -> ``interested``                        (un-skip)

``new`` and ``filtered_out`` are pipeline-owned and have no outgoing board
edges. Any pair absent from the map is illegal, including every self-edge and
every edge targeting ``scored``/``new``/``filtered_out`` — which is what
guarantees a triaged job can never re-enter the inbox (C-SM3, spec FR-003).
"""

from __future__ import annotations

# from_state -> the set of states the board may move it to. The ONLY legality
# rule set; extend here and both consumers follow.
ADJACENCY: dict[str, frozenset[str]] = {
    "scored": frozenset({"interested", "skipped"}),
    "interested": frozenset({"applied"}),
    "applied": frozenset({"interviewing", "interested"}),
    "interviewing": frozenset({"applied"}),
    "skipped": frozenset({"interested"}),
}


def allowed_targets(from_state: str) -> frozenset[str]:
    """The states ``from_state`` may transition to (empty if none/unknown)."""
    return ADJACENCY.get(from_state, frozenset())


def is_legal(from_state: str, to_state: str) -> bool:
    """True iff ``(from_state, to_state)`` is an allowed board transition.

    Unknown states, self-edges, and edges targeting pipeline-owned states all
    return ``False`` — they are simply absent from :data:`ADJACENCY`.
    """
    return to_state in allowed_targets(from_state)
