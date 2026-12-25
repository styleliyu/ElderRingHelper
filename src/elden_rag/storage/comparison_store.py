"""One immutable, explicitly pinned comparison snapshot per application."""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack
from hashlib import file_digest, sha256
from pathlib import Path
import sqlite3

from elden_rag.domain.comparison import ComparisonManifest
from elden_rag.domain.dataset import Publication
from elden_rag.storage.dataset_comparison import ComparisonReader


class ComparisonStore:
    def __init__(self, root: Path, pin: str, active: Mapping[str, Publication]) -> None:
        root = root.resolve(strict=True)
        manifest = (root / "manifest.json").resolve(strict=True)
        database = (root / "comparisons.sqlite3").resolve(strict=True)
        if manifest.parent != root or database.parent != root:
            raise ValueError("comparison files outside package")
        raw = manifest.read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("unapproved comparison manifest")
        self.manifest = ComparisonManifest.model_validate_json(raw, strict=True)
        base = self.manifest.base
        if active.get("eldenring") != base:
            raise ValueError("original publication mismatch")
        mods = tuple(m for m in self.manifest.mods if active.get(m.identity.dataset) == m)
        if not mods:
            raise ValueError("no matching active mod publication")
        self.owners = {p.identity.dataset: p.identity for p in (base, *mods)}
        with database.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != self.manifest.database_sha256:
                raise ValueError("comparison database mismatch")
        with ExitStack() as opening:
            db = sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True, check_same_thread=False)
            opening.callback(db.close)
            db.execute("PRAGMA query_only=ON")
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("unknown comparison database format")
            self.reader = ComparisonReader(db, base, mods)
            self._db = db
            opening.pop_all()

    def close(self) -> None:
        self._db.close()
