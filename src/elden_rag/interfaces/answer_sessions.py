"""Ephemeral, process-local BYOK sessions for the private web UI."""

from __future__ import annotations

from dataclasses import dataclass
import secrets
from threading import RLock
import time
from typing import Callable, Literal


SESSION_COOKIE_NAME = "elden_rag_answer_session"
DEFAULT_IDLE_TTL_SECONDS = 30 * 60
DEFAULT_ABSOLUTE_TTL_SECONDS = 8 * 60 * 60
SessionLookupStatus = Literal["active", "missing", "idle_expired", "absolute_expired"]


@dataclass(frozen=True, slots=True)
class AnswerSessionConfig:
    """The only secret-bearing object; it is never serialized or persisted."""

    provider: Literal["deepseek"]
    model: str
    credential: str


@dataclass(slots=True)
class _AnswerSession:
    config: AnswerSessionConfig
    created_at: float
    last_seen_at: float


class AnswerSessionStore:
    """Thread-safe in-memory sessions with idle and absolute expiry."""

    def __init__(
        self,
        *,
        idle_ttl_seconds: float = DEFAULT_IDLE_TTL_SECONDS,
        absolute_ttl_seconds: float = DEFAULT_ABSOLUTE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if idle_ttl_seconds <= 0 or absolute_ttl_seconds <= 0:
            raise ValueError("answer session TTLs must be positive")
        if idle_ttl_seconds > absolute_ttl_seconds:
            raise ValueError("idle TTL cannot exceed absolute TTL")
        self.idle_ttl_seconds = float(idle_ttl_seconds)
        self.absolute_ttl_seconds = float(absolute_ttl_seconds)
        self._clock = clock
        self._sessions: dict[str, _AnswerSession] = {}
        self._expired: dict[str, tuple[SessionLookupStatus, float]] = {}
        self._lock = RLock()

    def _purge_tombstones(self, now: float) -> None:
        stale = [
            session_id
            for session_id, (_, recorded_at) in self._expired.items()
            if now - recorded_at >= self.absolute_ttl_seconds
        ]
        for session_id in stale:
            del self._expired[session_id]

    def create(self, config: AnswerSessionConfig) -> str:
        if not config.credential:
            raise ValueError("answer session credential must be non-empty")
        session_id = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._purge_tombstones(now)
            self._sessions[session_id] = _AnswerSession(config, now, now)
        return session_id

    def resolve(
        self,
        session_id: str | None,
        *,
        touch: bool = True,
    ) -> tuple[SessionLookupStatus, AnswerSessionConfig | None]:
        if not session_id:
            return "missing", None
        now = self._clock()
        with self._lock:
            self._purge_tombstones(now)
            session = self._sessions.get(session_id)
            if session is None:
                expired = self._expired.get(session_id)
                if expired is not None:
                    return expired[0], None
                return "missing", None
            if now - session.created_at >= self.absolute_ttl_seconds:
                del self._sessions[session_id]
                self._expired[session_id] = ("absolute_expired", now)
                return "absolute_expired", None
            if now - session.last_seen_at >= self.idle_ttl_seconds:
                del self._sessions[session_id]
                self._expired[session_id] = ("idle_expired", now)
                return "idle_expired", None
            if touch:
                session.last_seen_at = now
            return "active", session.config

    def delete(self, session_id: str | None) -> bool:
        if not session_id:
            return False
        with self._lock:
            self._expired.pop(session_id, None)
            return self._sessions.pop(session_id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._expired.clear()


__all__ = [
    "AnswerSessionConfig",
    "AnswerSessionStore",
    "DEFAULT_ABSOLUTE_TTL_SECONDS",
    "DEFAULT_IDLE_TTL_SECONDS",
    "SESSION_COOKIE_NAME",
    "SessionLookupStatus",
]
