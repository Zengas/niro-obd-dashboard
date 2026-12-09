"""Abstract transport. Every write goes through ``verify_authorized``.

Subclasses implement ``_write_raw`` (private) and call ``_deliver`` with
incoming bytes. Nothing outside this module should call ``_write_raw``; a
test greps the source tree to enforce that.
"""

from __future__ import annotations

import abc
from collections.abc import Callable
from typing import Protocol

from nirodash.safety.guard import AuthorizedCommand, verify_authorized


class TransportTap(Protocol):
    def on_tx(self, data: bytes) -> None: ...
    def on_rx(self, data: bytes) -> None: ...


class TransportError(RuntimeError):
    """Connection-level failure; ``user_key`` is an i18n key for the UI."""

    def __init__(self, message: str, user_key: str = "err.transport"):
        super().__init__(message)
        self.user_key = user_key


class Transport(abc.ABC):
    def __init__(self) -> None:
        self.on_data: Callable[[bytes], None] | None = None
        self.on_disconnect: Callable[[], None] | None = None
        self.taps: list[TransportTap] = []

    @property
    @abc.abstractmethod
    def is_open(self) -> bool: ...

    @property
    def description(self) -> str:
        return type(self).__name__

    @abc.abstractmethod
    async def open(self) -> None: ...

    @abc.abstractmethod
    async def close(self) -> None: ...

    async def write(self, cmd: AuthorizedCommand) -> None:
        """Send an authorised command. Rejects anything else (ForbiddenCommandError)."""
        wire = verify_authorized(cmd)
        if not self.is_open:
            raise TransportError("transport not open", "err.not_connected")
        for tap in self.taps:
            tap.on_tx(wire)
        await self._write_raw(wire)

    @abc.abstractmethod
    async def _write_raw(self, data: bytes) -> None: ...

    def _deliver(self, data: bytes) -> None:
        for tap in self.taps:
            tap.on_rx(bytes(data))
        if self.on_data:
            self.on_data(bytes(data))
