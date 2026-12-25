"""Private SQLite inbox with atomic receipts and durable anonymous quotas."""

from __future__ import annotations

from contextlib import closing, contextmanager, suppress
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import time
from threading import RLock
from typing import Iterator

from elden_rag.domain.entry_feedback import FeedbackContent


class FeedbackError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def _close_reserved_file(fd: int) -> os.stat_result:
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def _discard_created_file(path: Path, created: os.stat_result) -> None:
    with suppress(FileNotFoundError):
        if created.st_ino and os.path.samestat(created, path.lstat()):
            path.unlink()


@contextmanager
def _copy_target(path: Path, fd: int) -> Iterator[sqlite3.Connection]:
    """Use only the exclusively created file and roll back an interrupted copy."""
    created = _close_reserved_file(fd)

    def verify_identity() -> None:
        if not os.path.samestat(created, path.lstat()):
            raise OSError("feedback copy destination was replaced")

    try:
        verify_identity()
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            verify_identity()
            yield db
        verify_identity()
    except BaseException:
        _discard_created_file(path, created)
        raise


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
        except (OSError, subprocess.SubprocessError):
            _discard_created_file(path, _close_reserved_file(fd))
            raise OSError("cannot restrict private output permissions") from None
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
    def _open(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        db = None
        try:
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
                db.execute("""CREATE TABLE feedback (
                        receipt_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
                        payload_hash TEXT NOT NULL, payload TEXT NOT NULL, profile TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'submitted', created_at REAL NOT NULL,
                        reviewed_at REAL
                    )""")
                db.execute("CREATE TABLE quota (client_hash TEXT NOT NULL, created_at REAL NOT NULL)")
                db.execute("CREATE INDEX quota_client ON quota(client_hash, created_at)")
                db.execute("CREATE TABLE daily (day INTEGER PRIMARY KEY, count INTEGER NOT NULL)")
                db.execute("CREATE TABLE salts (day INTEGER PRIMARY KEY, secret TEXT NOT NULL)")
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
        destination = destination.resolve()
        if destination.is_relative_to(self.directory):
            raise ValueError("backup must use a separate private directory")
        with self._connect() as db:
            fd = create_private_file(destination)
            with _copy_target(destination, fd) as backup:
                db.backup(backup)
                if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("backup verification failed")

    def restore(self, source: Path) -> None:
        with self._lock:
            if self.path.exists():
                raise ValueError("restore requires an empty destination inbox")
            source_uri = source.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(source_uri, uri=True)) as db:
                db.execute("PRAGMA query_only=ON")
                if (db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                        or db.execute("PRAGMA user_version").fetchone()[0] != 1):
                    raise ValueError("invalid feedback backup")
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                if os.name == "nt":
                    self._check_windows_permissions(created=True)
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with _copy_target(self.path, fd) as target:
                    db.backup(target)
