"""Read-only safety layer. SECURITY-CRITICAL: see CLAUDE.md section 1."""

from .guard import (
    AuthorizedCommand,
    CommandKind,
    ForbiddenCommandError,
    SafeCommandGuard,
    normalise,
    verify_authorized,
)

__all__ = [
    "AuthorizedCommand",
    "CommandKind",
    "ForbiddenCommandError",
    "SafeCommandGuard",
    "normalise",
    "verify_authorized",
]
