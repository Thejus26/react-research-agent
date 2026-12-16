"""Smoke tests for the assistant package."""

from importlib.metadata import version

import assistant


def test_version_matches_installed_metadata() -> None:
    """__version__ equals the installed distribution version (needs `pip install -e .`)."""
    assert assistant.__version__ == version("react-research-agent")
