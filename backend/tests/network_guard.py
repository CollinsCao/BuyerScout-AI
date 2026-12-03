"""Reject network sockets while leaving asyncio's local self-pipe usable."""

from __future__ import annotations

import socket

import pytest


def block_network(monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    """Fail closed on DNS and internet address families."""
    real_socket = socket.socket

    def guarded_socket(*args: object, **kwargs: object) -> socket.socket:
        family = args[0] if args else kwargs.get("family", socket.AF_INET)
        if family in {socket.AF_INET, socket.AF_INET6}:
            raise AssertionError(message)
        return real_socket(*args, **kwargs)  # type: ignore[arg-type]

    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(message)

    monkeypatch.setattr(socket, "socket", guarded_socket)
    monkeypatch.setattr(socket, "create_connection", fail)
    monkeypatch.setattr(socket, "getaddrinfo", fail)
