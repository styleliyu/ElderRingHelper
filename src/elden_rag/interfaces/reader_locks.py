"""Let the application own a reader, its cache and its locks together."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar
from weakref import ref

from fastapi import FastAPI, HTTPException, Request


_Reader = TypeVar("_Reader")


def bind_reader(app: FastAPI, reader: _Reader) -> Callable[[Request], _Reader]:
    """Bind once during route installation. Only capture the returned lookup in endpoints.

    FastAPI may retain the endpoint after the application is gone. A request takes
    a strong reference to the original reader, so concurrent users still share its
    original locks. Neither shutdown nor another mount needs to reset those locks.
    """
    if not hasattr(app.state, "_route_readers"):
        app.state._route_readers = {}
    key = object()
    app.state._route_readers[key] = reader
    owner = ref(app)

    def lookup(request: Request) -> _Reader:
        current = request.app
        if current is owner():
            readers = getattr(current.state, "_route_readers", None)
            if isinstance(readers, dict) and (value := readers.get(key)) is not None:
                return value
        raise HTTPException(503, "当前资料库读取器不可用", headers={"Cache-Control": "private, no-store"})

    return lookup
