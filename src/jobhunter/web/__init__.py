"""M5 — the Triage & Tracker Board web package.

A small FastAPI app served locally that reads the existing job store and lets a
human triage the scored inbox and track applications through to interviewing.
It writes only the `state` column (via `store.set_state`); there is no schema
change, no scheduler, and no LLM/network touchpoint (see specs/005).
"""
