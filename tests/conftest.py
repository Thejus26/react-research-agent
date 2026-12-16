"""Shared pytest fixtures for offline, deterministic testing."""

from __future__ import annotations

import socket
from typing import Any, Protocol

import pytest

from tests.fakes import reset_call_ids

# Every socket entry point that can open a connection, send a datagram or resolve a name.
_BLOCKED_SOCKET_METHODS = ("connect", "connect_ex", "sendto")
_BLOCKED_SOCKET_FUNCTIONS = ("getaddrinfo", "gethostbyname", "gethostbyname_ex")


class _MarkerLookup(Protocol):
    def get_closest_marker(self, name: str) -> object | None: ...


def is_live(node: _MarkerLookup) -> bool:
    """Return True when a test is marked ``live`` and may use the real network."""
    return node.get_closest_marker("live") is not None


def install_network_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch the socket module so any network use raises RuntimeError (undone by monkeypatch)."""

    def _blocked(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("network access is blocked in tests")

    for name in _BLOCKED_SOCKET_METHODS:
        monkeypatch.setattr(socket.socket, name, _blocked)
    for name in _BLOCKED_SOCKET_FUNCTIONS:
        monkeypatch.setattr(socket, name, _blocked)


@pytest.fixture(autouse=True)
def _reset_fake_call_ids() -> None:
    """Reset the fake tool-call id counter before every test."""
    reset_call_ids()


@pytest.fixture(autouse=True)
def _block_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Block real socket use in all tests not marked with @pytest.mark.live."""
    if is_live(request.node):
        return
    install_network_block(monkeypatch)
