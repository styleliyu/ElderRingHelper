"""Private SQLite inbox with atomic receipts and durable anonymous quotas."""

from __future__ import annotations

from contextlib import ExitStack, closing, contextmanager, suppress
import hashlib
import hmac
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import time
from threading import RLock
from typing import Iterator, TypeVar

from elden_rag.domain.entry_feedback import FeedbackContent


_SCHEMA_V1 = (
    """CREATE TABLE feedback (
        receipt_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
        payload_hash TEXT NOT NULL, payload TEXT NOT NULL, profile TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'submitted', created_at REAL NOT NULL,
        reviewed_at REAL
    )""",
    "CREATE TABLE quota (client_hash TEXT NOT NULL, created_at REAL NOT NULL)",
    "CREATE INDEX quota_client ON quota(client_hash, created_at)",
    "CREATE TABLE daily (day INTEGER PRIMARY KEY, count INTEGER NOT NULL)",
    "CREATE TABLE salts (day INTEGER PRIMARY KEY, secret TEXT NOT NULL)",
)


def _schema_statement(sql: str) -> str:
    # SQLite backups preserve the original DDL. Ignore layout changes in the v1 writer.
    return re.sub(r"\s*([(),])\s*", r"\1", " ".join(sql.split()))


def _verify_feedback_database(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] != 1:
        raise ValueError("not the feedback database schema")
    if tuple(row[0] for row in db.execute("PRAGMA integrity_check")) != ("ok",):
        raise ValueError("feedback database integrity check failed")
    # Match the inbox writer, including keys, defaults and indexes. Extra tables,
    # views or triggers are not part of a v1 inbox.
    query = "SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'"
    with closing(db.execute(query)) as schema:
        actual = {_schema_statement(row[0]) for row in schema}
    if actual != {_schema_statement(sql) for sql in _SCHEMA_V1}:
        raise ValueError("not the feedback database schema")


def _verify_feedback_rows(db: sqlite3.Connection) -> None:
    # SQLite accepts NULL in a TEXT PRIMARY KEY and non-numeric values in
    # numeric columns. Such files can pass integrity_check but fail on replay.
    query = """SELECT receipt_id, idempotency_key, status, profile, payload, payload_hash,
                      created_at, reviewed_at FROM feedback"""
    with closing(db.execute(query)) as records:
        for receipt, key, status, profile, payload, digest, created, reviewed in records:
            if (not isinstance(receipt, str) or not receipt or not isinstance(key, str)
                    or status not in {"submitted", "accepted", "rejected", "needs_info"}
                    or not isinstance(created, (int, float))
                    or (reviewed is not None and not isinstance(reviewed, (int, float)))):
                raise ValueError("invalid feedback receipt")
            if not isinstance(payload, str) or hashlib.sha256(payload.encode()).hexdigest() != digest:
                raise ValueError("invalid feedback payload")
            try:
                body = json.loads(payload)
            except (ValueError, RecursionError):
                raise ValueError("invalid feedback payload") from None
            if not isinstance(body, dict) or body.get("profile") != profile:
                raise ValueError("invalid feedback profile")
    query = "SELECT secret FROM salts UNION ALL SELECT client_hash FROM quota"
    with closing(db.execute(query)) as hashes:
        for (value,) in hashes:
            if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
                raise ValueError("invalid feedback quota data")
    query = """SELECT 1 FROM daily WHERE typeof(count) != 'integer' OR count <= 0
               UNION ALL SELECT 1 FROM quota WHERE typeof(created_at) NOT IN ('integer','real') LIMIT 1"""
    with closing(db.execute(query)) as invalid:
        if invalid.fetchone():
            raise ValueError("invalid feedback quota data")


_Resource = TypeVar("_Resource", sqlite3.Connection, ExitStack)


@contextmanager
def _closing_snapshot(resource: _Resource) -> Iterator[_Resource]:
    """A close or rollback failure must not hide the original interruption."""
    try:
        yield resource
    except BaseException as first:
        try:
            resource.close()
        except BaseException as cleanup:
            failures = [cleanup]
            if first.__cause__ is not None:
                failures.insert(0, first.__cause__)
            raise first from BaseExceptionGroup("feedback snapshot cleanup failed", failures)
        raise
    else:
        resource.close()


@contextmanager
def feedback_snapshot_connection(path: Path, *, read_only: bool) -> Iterator[sqlite3.Connection]:
    """Pin the source through validation, copying and comparison."""
    mode = "ro" if read_only else "rw"
    with _closing_snapshot(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)) as db:
        if read_only:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            _verify_feedback_database(db)
            _verify_feedback_rows(db)
        yield db


def _check_copy_progress(status: int, remaining: int, total: int) -> None:
    # sqlite3.backup would otherwise keep retrying a locked database indefinitely.
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise sqlite3.OperationalError("feedback database is busy, retry the backup")


def copy_feedback_snapshot(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    """Compare every receipt and quota row with the pinned source before accepting the copy."""
    source.backup(target, progress=_check_copy_progress)
    _verify_feedback_database(target)
    for table in ("feedback", "quota", "daily", "salts"):
        query = f"SELECT rowid, * FROM {table} ORDER BY rowid"
        with closing(source.execute(query)) as original, closing(target.execute(query)) as copied:
            for row, other in zip_longest(original, copied):
                if row is None or other is None or tuple(row) != tuple(other):
                    raise ValueError("feedback snapshot differs from its source")


def check_feedback_destination(path: Path) -> None:
    """Never let SQLite replay or remove another generation's recovery files."""
    if any(os.path.lexists(path.with_name(path.name + suffix)) for suffix in ("-journal", "-wal", "-shm")):
        raise ValueError("feedback destination has existing SQLite recovery files")


class FeedbackError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def _discard_created_file(path: Path, created: os.stat_result) -> None:
    with suppress(FileNotFoundError):
        if created.st_ino and os.path.samestat(created, path.lstat()):
            path.unlink()


def _close_reserved_file(path: Path, fd: int, rollback: ExitStack) -> os.stat_result:
    try:
        created = os.fstat(fd)
        rollback.callback(_discard_created_file, path, created)
        return created
    finally:
        os.close(fd)


def _verify_identity(path: Path, created: os.stat_result) -> None:
    if not os.path.samestat(created, path.lstat()):
        raise OSError("feedback copy destination was replaced")


def _copy_to_reserved_file(
    source: sqlite3.Connection, path: Path, fd: int, rollback: ExitStack,
) -> os.stat_result:
    """Keep rollback armed until both connections have closed and ownership is confirmed."""
    created = _close_reserved_file(path, fd, rollback)
    _verify_identity(path, created)
    check_feedback_destination(path)
    with feedback_snapshot_connection(path, read_only=False) as target, target:
        _verify_identity(path, created)
        copy_feedback_snapshot(source, target)
    return created


def create_private_file(path: Path) -> int:
    """Create exclusively and restrict the file before writing private content."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    if os.name == "nt":
        try:
            result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", """
                $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
                & icacls.exe $env:ELDEN_FEEDBACK_PRIVATE_FILE /inheritance:r /grant:r "*$($sid):F" | Out-Null
                exit $LASTEXITCODE
            """], env={**{k: v for k, v in os.environ.items() if k.lower() != "psmodulepath"},
                       "ELDEN_FEEDBACK_PRIVATE_FILE": str(path.resolve())}, capture_output=True, timeout=15)
            if result.returncode:
                raise OSError("cannot restrict private output permissions")
        except BaseException as exc:
            with ExitStack() as rollback:
                _close_reserved_file(path, fd, rollback)
            if isinstance(exc, (OSError, subprocess.SubprocessError)):
                raise OSError("cannot restrict private output permissions") from None
            raise
    return fd


class FeedbackRepository:
    """One connection per operation. No automatic retention of user content."""

    def __init__(self, directory: Path, *, capacity_bytes: int = 100 * 1024 * 1024) -> None:
        self.directory = directory.resolve()
        self.path = self.directory / "feedback.sqlite3"
        self.capacity_bytes = capacity_bytes
        self._permissions_checked = False
        self._lock = RLock()

    def _check_windows_permissions(self, *, created: bool) -> None:
        if self._permissions_checked:
            return
        # Pass the path as data, never interpolate it into PowerShell source.
        script = """
            $ErrorActionPreference = 'Stop'
            $dir = $env:ELDEN_FEEDBACK_ACL_TARGET
            $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
            if ($env:ELDEN_FEEDBACK_ACL_CREATED -eq '1') {
                & icacls.exe $dir /inheritance:r /grant:r "*$($sid):(OI)(CI)F" | Out-Null
                if ($LASTEXITCODE -ne 0) { exit 1 }
            }
            $acl = Get-Acl -LiteralPath $dir -ErrorAction Stop
            if (-not $acl.AreAccessRulesProtected) { exit 1 }
            foreach ($rule in $acl.Access) {
                if ($rule.AccessControlType -eq 'Allow') {
                    $id = $rule.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value
                    if ($id -notin @($sid, 'S-1-5-18', 'S-1-5-32-544')) { exit 1 }
                }
            }
            $database = Join-Path $dir 'feedback.sqlite3'
            if (Test-Path -LiteralPath $database) {
                foreach ($rule in (Get-Acl -LiteralPath $database -ErrorAction Stop).Access) {
                    if ($rule.AccessControlType -eq 'Allow') {
                        $id = $rule.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value
                        if ($id -notin @($sid, 'S-1-5-18', 'S-1-5-32-544')) { exit 1 }
                    }
                }
            }
        """
        try:
            result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                    env={**{k: v for k, v in os.environ.items() if k.lower() != "psmodulepath"},
                                         "ELDEN_FEEDBACK_ACL_TARGET": str(self.directory),
                                         "ELDEN_FEEDBACK_ACL_CREATED": "1" if created else "0"},
                                    capture_output=True, timeout=15)
            if result.returncode:
                raise FeedbackError(503, "feedback_permissions")
        except (OSError, subprocess.SubprocessError):
            raise FeedbackError(503, "feedback_permissions") from None
        self._permissions_checked = True

    def _size(self) -> int:
        # Include WAL, rollback journal, and any operator logs in the dedicated inbox.
        return sum(p.stat().st_size for p in self.directory.rglob("*") if p.is_file())

    @contextmanager
    def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        with self._lock:
            with self._open(create=create) as db:
                yield db

    @contextmanager
    def _open(self, *, create: bool = False, read_only: bool = False) -> Iterator[sqlite3.Connection]:
        db = None
        try:
            if create and read_only:
                raise ValueError("cannot create a read-only feedback inbox")
            if create:
                created = not self.directory.exists()
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                created = False
            if self.directory.is_symlink() or self.path.is_symlink():
                raise FeedbackError(503, "feedback_unavailable")
            if os.name != "nt" and self.directory.stat().st_mode & 0o077:
                raise FeedbackError(503, "feedback_permissions")
            if os.name == "nt":
                self._check_windows_permissions(created=created)
            if not self.path.exists():
                if not create:
                    raise FeedbackError(503, "feedback_unavailable")
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            if os.name != "nt" and self.path.stat().st_mode & 0o077:
                raise FeedbackError(503, "feedback_permissions")
            if read_only:
                with feedback_snapshot_connection(self.path, read_only=True) as snapshot:
                    yield snapshot
                return
            db = sqlite3.connect(f"{self.path.as_uri()}?mode=rw", uri=True, timeout=5)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA journal_mode=DELETE")
            # Reserve a full database-sized rollback journal plus overhead.
            reserve = min(1024 * 1024, self.capacity_bytes // 16)
            pages = max(1, (self.capacity_bytes // 2 - reserve) // 4096)
            db.execute(f"PRAGMA max_page_count={pages}")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and create:
                for statement in _SCHEMA_V1:
                    db.execute(statement)
                db.execute("PRAGMA user_version=1")
            elif version != 1:
                raise FeedbackError(503, "feedback_schema_unavailable")
            db.commit()
            yield db
        except (OSError, sqlite3.Error):
            raise FeedbackError(503, "feedback_unavailable") from None
        finally:
            if db is not None:
                db.close()

    def submit(self, payload: FeedbackContent, key: str, client: str, profile: str,
               *, now: float | None = None) -> tuple[dict[str, str], bool]:
        now = time.time() if now is None else now
        serialized = json.dumps({**payload.model_dump(), "profile": profile},
                                ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        with self._connect(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT receipt_id, payload_hash FROM feedback WHERE idempotency_key=?",
                             (key,)).fetchone()
            if old:
                if old["payload_hash"] != digest:
                    raise FeedbackError(409, "idempotency_conflict")
                return {"receipt_id": old["receipt_id"], "status": "submitted"}, False
            if self._size() + 65536 > self.capacity_bytes:
                raise FeedbackError(503, "feedback_capacity")
            day = int(now // 86400)
            db.execute("INSERT OR IGNORE INTO salts VALUES (?, ?)", (day, secrets.token_hex(32)))
            # Keep yesterday's salt briefly to enforce a rolling window at midnight.
            hashes = [hmac.new(bytes.fromhex(row["secret"]), client.encode(), hashlib.sha256).hexdigest()
                      for row in db.execute("SELECT secret FROM salts WHERE day>=?", (day - 1,))]
            placeholders = ",".join("?" for _ in hashes)
            count = db.execute(f"SELECT count(*) FROM quota WHERE client_hash IN ({placeholders}) AND created_at>?",
                               (*hashes, now - 600)).fetchone()[0]
            daily = db.execute("SELECT count FROM daily WHERE day=?", (day,)).fetchone()
            if count >= 5 or (daily and daily[0] >= 500):
                raise FeedbackError(429, "feedback_rate_limit")
            receipt = secrets.token_urlsafe(24)
            db.execute("INSERT INTO feedback (receipt_id,idempotency_key,payload_hash,payload,profile,created_at) VALUES (?,?,?,?,?,?)",
                       (receipt, key, digest, serialized, profile, now))
            salt = db.execute("SELECT secret FROM salts WHERE day=?", (day,)).fetchone()[0]
            client_hash = hmac.new(bytes.fromhex(salt), client.encode(), hashlib.sha256).hexdigest()
            db.execute("DELETE FROM quota WHERE created_at<=?", (now - 600,))
            db.execute("DELETE FROM salts WHERE day<?", (day - 1,))
            db.execute("DELETE FROM daily WHERE day<?", (day,))
            db.execute("INSERT INTO quota VALUES (?, ?)", (client_hash, now))
            db.execute("INSERT INTO daily VALUES (?,1) ON CONFLICT(day) DO UPDATE SET count=count+1", (day,))
            if self._size() > self.capacity_bytes:
                raise FeedbackError(503, "feedback_capacity")
            db.commit()
            return {"receipt_id": receipt, "status": "submitted"}, True

    def replay(self, payload: FeedbackContent, key: str, profile: str) -> dict[str, str] | None:
        if not self.path.exists():
            return None
        serialized = json.dumps({**payload.model_dump(), "profile": profile},
                                ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        with self._connect() as db:
            old = db.execute("SELECT receipt_id,payload_hash FROM feedback WHERE idempotency_key=?", (key,)).fetchone()
            if old is None:
                return None
            if old["payload_hash"] != digest:
                raise FeedbackError(409, "idempotency_conflict")
            return {"receipt_id": old["receipt_id"], "status": "submitted"}

    def rows(self, *, status: str | None = None, limit: int = 100, offset: int = 0) -> list[dict]:
        with self._connect() as db:
            result = db.execute("SELECT * FROM feedback WHERE (? IS NULL OR status=?) ORDER BY created_at,receipt_id LIMIT ? OFFSET ?",
                                (status, status, limit, offset))
            return [dict(row) for row in result]

    def review(self, receipt: str, status: str) -> None:
        if status not in {"accepted", "rejected", "needs_info"}:
            raise ValueError("unsupported review status")
        with self._connect() as db:
            with db:
                if not db.execute("UPDATE feedback SET status=?,reviewed_at=? WHERE receipt_id=?",
                                  (status, time.time(), receipt)).rowcount:
                    raise ValueError("receipt not found")

    def prune(self, *, now: float | None = None) -> int:
        cutoff = (time.time() if now is None else now) - 90 * 86400
        with self._connect() as db:
            with db:
                count = db.execute("DELETE FROM feedback WHERE created_at<?", (cutoff,)).rowcount
            return count

    def backup(self, destination: Path) -> None:
        destination = destination.parent.resolve() / destination.name
        if destination.is_relative_to(self.directory):
            raise ValueError("backup must use a separate private directory")
        check_feedback_destination(destination)
        with self._lock, _closing_snapshot(ExitStack()) as rollback:
            with self._open(read_only=True) as db:
                fd = create_private_file(destination)
                identity = _copy_to_reserved_file(db, destination, fd, rollback)
            _verify_identity(destination, identity)
            rollback.pop_all()

    def restore(self, source: Path) -> None:
        with self._lock, _closing_snapshot(ExitStack()) as rollback:
            if self.path.exists() or self.path.is_symlink():
                raise ValueError("restore requires an empty destination inbox")
            check_feedback_destination(self.path)
            with feedback_snapshot_connection(source.resolve(), read_only=True) as db:
                try:
                    self.directory.mkdir(mode=0o700, parents=True)
                    created = True
                except FileExistsError:
                    created = False
                if not self.directory.is_dir() or self.directory.is_symlink():
                    raise FeedbackError(503, "feedback_unavailable")
                if os.name == "nt":
                    self._permissions_checked = False
                    self._check_windows_permissions(created=created)
                elif self.directory.stat().st_mode & 0o077:
                    raise FeedbackError(503, "feedback_permissions")
                size = db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA page_count").fetchone()[0]
                if self._size() + size > self.capacity_bytes:
                    raise FeedbackError(503, "feedback_capacity")
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                identity = _copy_to_reserved_file(db, self.path, fd, rollback)
            _verify_identity(self.path, identity)
            rollback.pop_all()
