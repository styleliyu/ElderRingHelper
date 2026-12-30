"""Reader ownership must survive concurrent work without pinning retired applications."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import gc
from threading import Event, Lock, RLock
from weakref import ref

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import pytest

from elden_rag.interfaces.reader_locks import bind_reader


pytestmark = pytest.mark.synthetic_contract


class _Index:
    def __init__(self, name: str, *, reentrant: bool = False) -> None:
        self.name = name
        self.lock = RLock() if reentrant else Lock()
        self.entries: list[int] = []

    def read(self) -> str:
        with self.lock:
            self.entries.append(len(self.entries) + 1)
            return f"{self.name}:{self.entries[-1]}"


def _install(app: FastAPI, name: str, reentrant: bool):
    reader = _Index(name, reentrant=reentrant)
    lookup = bind_reader(app, reader)

    @app.get("/lookup")
    def endpoint(request: Request) -> str:
        return lookup(request).read()

    return endpoint, [ref(app), ref(app.state), ref(reader), ref(reader.lock)]


def _mount_and_read():
    root, child = FastAPI(), FastAPI()
    main, main_refs = _install(root, "root", False)
    other, other_refs = _install(child, "child", True)
    root.mount("/child", child)
    with TestClient(root) as client:
        for count in (1, 2):
            assert client.get("/lookup").json() == f"root:{count}"
            assert client.get("/child/lookup").json() == f"child:{count}"
    return [main, other], main_refs + other_refs


def test_retained_endpoints_release_each_mount_and_both_native_locks():
    retained = []
    for _ in range(2):
        endpoints, refs = _mount_and_read()
        retained.extend(endpoints)
        gc.collect()
        assert all(handle() is None for handle in refs)
    assert len(set(retained)) == 4


@pytest.mark.parametrize("failure", ["removed", "empty", "invalid"])
def test_wrong_app_and_missing_binding_fail_closed(failure: str):
    root, child = FastAPI(), FastAPI()
    lookup = bind_reader(root, _Index("root"))
    bind_reader(child, _Index("child"))
    # Even a copied state must not let a child reuse a parent's private binding.
    child.state = root.state
    with pytest.raises(HTTPException) as wrong:
        lookup(Request({"type": "http", "app": child}))
    assert wrong.value.status_code == 503
    if failure == "removed":
        del root.state._route_readers
    else:
        root.state._route_readers = {} if failure == "empty" else None
    with pytest.raises(HTTPException) as missing:
        lookup(Request({"type": "http", "app": root}))
    assert missing.value.status_code == 503
    assert missing.value.headers == {"Cache-Control": "private, no-store"}


def test_multiple_bindings_keep_identity_and_reentrant_lock_semantics():
    app = FastAPI()
    request = Request({"type": "http", "app": app})
    first, second = _Index("one", reentrant=True), _Index("two", reentrant=True)
    reader, other = bind_reader(app, first), bind_reader(app, second)
    assert reader(request) is first and other(request) is second
    assert reader(request).lock is not other(request).lock
    with first.lock:
        assert reader(request).lock.acquire(blocking=False)
        reader(request).lock.release()
    assert reader(request).read() == "one:1"


@pytest.mark.parametrize("reentrant", [False, True])
def test_active_reader_and_waiter_keep_the_same_lock_until_their_calls_finish(reentrant: bool):
    app = FastAPI()
    request = Request({"type": "http", "app": app})
    lookup = bind_reader(app, _Index("old", reentrant=reentrant))
    reader = lookup(request)
    lock_ref = ref(reader.lock)
    ready = Event()

    def waiter(active: _Index) -> str:
        ready.set()
        return active.read()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with reader.lock:
            pending = pool.submit(waiter, lookup(request))
            assert ready.wait(timeout=5)
            del request, app
            gc.collect()
            replacement = FastAPI()
            new_lookup = bind_reader(replacement, _Index("new"))
            assert new_lookup(Request({"type": "http", "app": replacement})).read() == "new:1"
            assert reader.lock is lock_ref() and not pending.done()
            reader.entries.append(1)
        assert pending.result(timeout=5) == "old:2"
    del reader
    gc.collect()
    assert lock_ref() is None
