"""T008 [Foundational] — the FastAPI app factory for the board (specs/005).

Builds the locally-served Triage & Tracker board: Jinja2-rendered HTML, PRG for
transitions, no JSON API and no outbound network call (contracts/http.md). This
module owns the app skeleton — the app factory, template configuration, the
route table, per-action correlation ids, and the catch-all error handler. The
individual handlers start as thin stubs here and are filled in by the
user-story tasks (triage: T015/T016, tracker: T025).

Observability (C-H4 / Constitution VIII): every request is stamped with a
correlation id (``request.state.correlation_id``) that handlers thread into
their traces, and any unhandled exception is routed to ``obs.notify_error`` with
**metadata only** — method, path, correlation id, exception type — never a
resume/prefs/profile/job-description payload, returning a generic 500.
"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from jobhunter import obs
from jobhunter.store import db
from jobhunter.web import views

TEMPLATES_DIR = Path(__file__).parent / "templates"

# The `to_state` values a board form may request. Anything else is a malformed
# request (400) regardless of the job's current state (C-H3).
_KNOWN_TARGETS = frozenset({"interested", "skipped", "applied", "interviewing"})


async def _form(request: Request) -> dict[str, str]:
    """Parse a URL-encoded POST body with the stdlib (no python-multipart dep)."""
    raw = (await request.body()).decode("utf-8")
    return {key: values[0] for key, values in parse_qs(raw).items()}


def create_app() -> FastAPI:
    """Construct and return the board's FastAPI application.

    A factory (not a module-level singleton) so tests and the CLI each get an
    isolated app instance, and so the store path resolves per-process from the
    environment rather than at import time.
    """
    app = FastAPI(title="jobhunter board", docs_url=None, redoc_url=None)
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    app.state.templates = templates
    log = obs.get_logger("web")

    @app.middleware("http")
    async def _correlate(request: Request, call_next):
        """Mint a correlation id per action so a request is traceable end to end."""
        request.state.correlation_id = obs.new_run_id()
        return await call_next(request)

    @app.exception_handler(Exception)
    async def _on_unhandled(request: Request, exc: Exception) -> HTMLResponse:
        """Route any unhandled error to notify_error (metadata only) → generic 500."""
        correlation_id = getattr(request.state, "correlation_id", "-")
        log.error(
            "web unhandled error path=%s method=%s corr=%s error=%s",
            request.url.path,
            request.method,
            correlation_id,
            type(exc).__name__,
        )
        obs.notify_error(
            f"board error: {request.method} {request.url.path} "
            f"[{type(exc).__name__}] corr={correlation_id}"
        )
        return HTMLResponse(
            "<h1>Something went wrong</h1><p>The request could not be completed.</p>",
            status_code=500,
        )

    @app.get("/", include_in_schema=False)
    async def _root() -> RedirectResponse:
        """Default landing → the triage inbox (C-H, route table)."""
        return RedirectResponse(url="/triage", status_code=303)

    @app.get("/triage", response_class=HTMLResponse)
    async def _triage(request: Request) -> HTMLResponse:
        """Render the scored inbox, highest score first (US1, C-H1)."""
        cards = views.triage_inbox()
        return templates.TemplateResponse(
            request, "triage.html", {"cards": cards}
        )

    @app.get("/tracker", response_class=HTMLResponse)
    async def _tracker(request: Request) -> HTMLResponse:
        """Render the tracker, grouped by stage → work mode/location (US3, C-H2)."""
        stages = views.tracker_board()
        return templates.TemplateResponse(
            request,
            "tracker.html",
            {
                "stages": stages,
                "tracker_actions": views.tracker_actions,
                "total": sum(stage.count for stage in stages),
            },
        )

    @app.post("/jobs/transition")
    async def _transition(request: Request):
        """Apply a triage/tracker transition, then redirect back (PRG, C-H3).

        The target job id travels in the form body (a hidden field), not the URL
        path, because ids are free-form text (``title|company|city``) that may
        contain any character — including ``/``, which a path parameter can't
        carry. Keeping it in the body sidesteps all path-encoding hazards.

        Observability (T017 / FR-018): one trace per attempt carrying job id +
        from→to + outcome + duration under the request's correlation id —
        metadata only, never any job/profile payload.
        """
        corr = getattr(request.state, "correlation_id", "-")
        form = await _form(request)
        job_id = form.get("job_id", "")
        to_state = form.get("to_state", "")
        origin = form.get("origin", "triage")
        redirect_to = "/tracker" if origin == "tracker" else "/triage"

        # A missing job id is a malformed request → 400, no read.
        if not job_id:
            log.warning("transition missing-job_id to=%r corr=%s", to_state, corr)
            return HTMLResponse("Missing job id.", status_code=400)

        # A `to_state` outside the board vocabulary is malformed → 400, no read.
        if to_state not in _KNOWN_TARGETS:
            log.warning(
                "transition bad-to_state job=%s to=%r corr=%s", job_id, to_state, corr
            )
            return HTMLResponse("Unknown target state.", status_code=400)

        job = db.get_job(job_id)
        from_state = job["state"] if job else None
        start = time.monotonic()
        try:
            applied = db.set_state(job_id, to_state)
        except db.IllegalTransition:
            elapsed = (time.monotonic() - start) * 1000
            log.info(
                "transition rejected job=%s from=%s to=%s corr=%s duration_ms=%.0f",
                job_id, from_state, to_state, corr, elapsed,
            )
            return HTMLResponse(
                "That move isn't allowed from the job's current stage.",
                status_code=400,
            )

        elapsed = (time.monotonic() - start) * 1000
        if not applied:
            log.info(
                "transition not-found job=%s to=%s corr=%s duration_ms=%.0f",
                job_id, to_state, corr, elapsed,
            )
            return HTMLResponse("No such job.", status_code=404)

        log.info(
            "transition ok job=%s from=%s to=%s corr=%s duration_ms=%.0f",
            job_id, from_state, to_state, corr, elapsed,
        )
        return RedirectResponse(url=redirect_to, status_code=303)

    return app
