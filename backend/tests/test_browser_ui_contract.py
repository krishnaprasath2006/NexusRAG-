"""Prevent stale first-run selectors in the manual real-browser acceptance script."""
from pathlib import Path


def test_first_run_acceptance_label_matches_react_ui():
    root = Path(__file__).resolve().parents[2]
    acceptance = (root / "scripts" / "browser-acceptance.py").read_text(encoding="utf-8")
    react_ui = (root / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert "browser('wait','--text','Create your workspace')" in acceptance
    assert "'Create your workspace'" in react_ui
    assert "browser('wait','--text','Set up this install')" not in acceptance
