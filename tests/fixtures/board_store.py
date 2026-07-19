"""T003 — shared seeder for the M5 board tests (specs/005).

Seeds a temp SQLite store with a realistic spread of jobs across the lifecycle
so every downstream board test (transition graph, `set_state`, inbox/tracker
view-models, HTTP handlers, card assembly) can build the board over real data
without running discovery or scoring. It reuses the existing `store.db`
init/upsert helpers — the only thing missing from a real pipeline run is the
pipeline itself.

The scored rows cover the cases the view-model/card tests care about:

* varied `score` so ordering (descending, ties broken by `id`) is observable;
* valid `breakdown` JSON in the real `ScoreBreakdown` shape (`overall`,
  `components[name] = {value, weight, inferred}`, `computed_at`), including a
  proxy-derived component flagged ``inferred: true`` (WLB-from-company-type) so
  the "label inferred signals" rule (FR-009) is exercisable;
* valid `matched_skills` JSON (a list of literal skill hits);
* **some with a ``reason`` and some without** (the optional re-rank reason);
* **at least one with no ``apply_url``** (optional apply link degrades cleanly);

plus one ``filtered_out`` and one ``new`` job so the inbox/tracker queries can
be shown to exclude everything that is not a live decision.
"""

from __future__ import annotations

import json
from pathlib import Path

from jobhunter.store import db


def _breakdown(overall: float, *, comp: float, wlb_inferred: bool = True) -> str:
    """A self-contained `ScoreBreakdown`-shaped JSON blob for one job.

    `wlb` is the proxy component (inferred from company type); `comp` and
    `skills` are measured. The weighted values need not sum to `overall` — the
    display layer reads the parts, it does not recompute the total.
    """
    return json.dumps(
        {
            "overall": overall,
            "components": {
                "comp": {"value": comp, "weight": 0.35, "inferred": False},
                "skills": {"value": 0.80, "weight": 0.40, "inferred": False},
                "wlb": {"value": 0.60, "weight": 0.25, "inferred": wlb_inferred},
            },
            "computed_at": "2026-07-18T00:00:00+00:00",
        }
    )


# The canonical board seed. Order here is irrelevant — tests assert ordering
# from the query, not from insertion order.
_SEED: tuple[dict, ...] = (
    {
        "id": "scoring:job-a",
        "source": "jsearch",
        "title": "Staff Backend Engineer",
        "company": "Northwind Systems",
        "location": "Bangalore, India",
        "city": "Bangalore",
        "country": "India",
        "work_mode": "remote",
        "description": "Own the payments platform. Python, PostgreSQL, AWS.",
        "employment_type": "full_time",
        "salary": "55 LPA",
        "apply_url": "https://example.com/jobs/a",
        "score": 0.91,
        "breakdown": _breakdown(0.91, comp=0.90),
        "matched_skills": json.dumps(["python", "postgresql", "aws"]),
        "reason": "Re-ranked up: strong comp and a remote-first team.",
        "state": "scored",
    },
    {
        "id": "scoring:job-b",
        "source": "adzuna",
        "title": "Senior Platform Engineer",
        "company": "Acme Corp",
        "location": "Remote",
        "city": None,
        "country": "India",
        "work_mode": "remote",
        "description": "Kubernetes, Go, and a big migration. No apply link here.",
        "employment_type": "full_time",
        "salary": "48 LPA",
        # apply_url intentionally omitted — the card must render without it.
        "score": 0.78,
        "breakdown": _breakdown(0.78, comp=0.70),
        "matched_skills": json.dumps(["kubernetes", "go"]),
        # reason intentionally omitted — no re-rank note on this one.
        "state": "scored",
    },
    {
        "id": "scoring:job-c",
        "source": "jsearch",
        "title": "Backend Engineer",
        "company": "BuildStack Technologies",
        "location": "Hyderabad, India",
        "city": "Hyderabad",
        "country": "India",
        "work_mode": "hybrid",
        "description": "Django monolith, growing team.",
        "employment_type": "full_time",
        "salary": "38 LPA",
        "apply_url": "https://example.com/jobs/c",
        "score": 0.64,
        "breakdown": _breakdown(0.64, comp=0.55),
        "matched_skills": json.dumps(["python", "django"]),
        # no reason — exercises the "renders cleanly without a reason" case.
        "state": "scored",
    },
    {
        "id": "scoring:job-filtered",
        "source": "adzuna",
        "title": "PHP Developer",
        "company": "Legacy Web Co",
        "location": "Pune, India",
        "city": "Pune",
        "country": "India",
        "work_mode": "onsite",
        "description": "Below the comp floor; filtered before scoring.",
        "employment_type": "full_time",
        "salary": "12 LPA",
        "state": "filtered_out",
    },
    {
        "id": "discovery:job-new",
        "source": "jsearch",
        "title": "Data Engineer",
        "company": "Freshly Seen Inc",
        "location": "Bangalore, India",
        "city": "Bangalore",
        "country": "India",
        "work_mode": "hybrid",
        "description": "Discovered this run, not yet scored.",
        "employment_type": "full_time",
        "salary": "40 LPA",
        "state": "new",
    },
)


def seed_board_store(home: Path) -> Path:
    """Initialise a store under `home` and seed it with the board fixture.

    `home` becomes the JOBHUNTER_HOME the store resolves `jobs.db` under, so the
    caller monkeypatches that env var to `home` (see the `board_home` fixture in
    conftest.py). Returns the path to the seeded `jobs.db`.
    """
    db_file = db.init_db()
    for job in _SEED:
        db.upsert_job(dict(job))
    return db_file
