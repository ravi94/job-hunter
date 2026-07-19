"""T010 [Foundational] — CLI wiring for `jobhunter board` (specs/005).

Mirrors `test_cli_score.py`'s precondition pattern. The board is user-launched
and manual (contracts/cli.md): a missing store fails fast with an actionable,
non-zero error and starts no server (C-CLI2); `--host`/`--port` are parsed and
handed to the uvicorn launch (verified with `uvicorn.run` patched, so nothing
binds); and the command touches no discovery/scoring/LLM path (C-CLI3). The
real serve blocks until Ctrl-C, so every test patches `uvicorn.run`.
"""

from __future__ import annotations

import pytest

from jobhunter.cli import main


@pytest.fixture(autouse=True)
def _isolated_home(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBHUNTER_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def _no_bind(monkeypatch):
    """Patch `uvicorn.run` so a launch records its args instead of binding."""
    calls: list[tuple[tuple, dict]] = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: calls.append((a, k)))
    return calls


def test_missing_store_errors_and_starts_no_server(capsys, _no_bind):
    rc = main(["board"])

    assert rc != 0
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("error: ")
    assert "init" in err  # actionable: points at `jobhunter init`/`db init`
    assert _no_bind == []  # never reached the launch


def test_defaults_to_localhost_8000(capsys, _no_bind):
    from jobhunter.store import db

    db.init_db()

    rc = main(["board"])

    assert rc == 0
    assert len(_no_bind) == 1
    _args, kwargs = _no_bind[0]
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 8000
    out, _err = capsys.readouterr()
    assert "http://127.0.0.1:8000" in out


def test_parses_and_passes_host_and_port(capsys, _no_bind):
    from fastapi import FastAPI

    from jobhunter.store import db

    db.init_db()

    rc = main(["board", "--host", "0.0.0.0", "--port", "9001"])

    assert rc == 0
    assert len(_no_bind) == 1
    args, kwargs = _no_bind[0]
    # The app factory's product is what gets served.
    assert isinstance(args[0], FastAPI)
    assert kwargs["host"] == "0.0.0.0"
    assert kwargs["port"] == 9001


def test_manual_only_runs_no_discovery_or_scoring(capsys, monkeypatch, _no_bind):
    """C-CLI3 — launching the board triggers no pipeline/LLM work."""
    from jobhunter.store import db

    db.init_db()

    def _boom(*_a, **_k):
        raise AssertionError("board must not run the pipeline")

    monkeypatch.setattr("jobhunter.discovery.run.run_discovery", _boom)
    monkeypatch.setattr("jobhunter.scoring.run.run_scoring", _boom)

    rc = main(["board"])

    assert rc == 0
    assert len(_no_bind) == 1
