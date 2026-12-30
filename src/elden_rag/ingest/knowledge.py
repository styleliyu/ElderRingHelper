"""Offline release adapters. Inputs are immutable, outputs are created from scratch."""
from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from typing import Iterator

from elden_rag.domain.dataset import Fact, Icon, Inherit, Mapping, Publication, Release, ReleaseSpec, Slot, effective


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def release_id(owner: Release) -> str:
    return encode([owner.game, owner.dataset, owner.release])


@contextmanager
def create_store(path: Path) -> Iterator[sqlite3.Connection]:
    # Baseline builders may commit, VACUUM and inspect this path inside the
    # context. A rollback alone leaves even an empty store blocking retries.
    created = None
    try:
        with path.open("xb") as handle:
            created = os.fstat(handle.fileno())
        with closing(sqlite3.connect(path)) as db, db:
            db.row_factory = sqlite3.Row
            schema = Path(__file__).parents[1] / "storage/knowledge.sql"
            # executescript commits any preceding transaction. Enable foreign keys before BEGIN.
            db.executescript("PRAGMA foreign_keys=ON; BEGIN;\n" + schema.read_text(encoding="utf8"))
            yield db
            if db.execute("SELECT 1 FROM releases WHERE rag_hash IS NULL").fetchone():
                raise ValueError("unpublished draft")
            if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("invalid knowledge projection")
    except BaseException as error:
        try:
            if created is not None and os.path.samestat(created, path.lstat()):
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError as cleanup:
            error.add_note(f"Failed to remove incomplete knowledge store: {cleanup}")
        raise


class Writer:
    def __init__(self, db: sqlite3.Connection, publication: ReleaseSpec):
        self.db = db
        self.pub = publication
        owner = publication.identity
        self.key = release_id(owner)
        db.execute("INSERT INTO releases VALUES(?,?,?,?,?,?,?,?)",
                   (self.key, owner.game, owner.dataset, owner.release, publication.scope,
                    release_id(publication.baseline) if publication.baseline else None,
                    publication.rag_sha256 if isinstance(publication, Publication) else None,
                    publication.detail_sha256 if isinstance(publication, Publication) else None))

    def bind(self, rag_hash: str, detail_hash: str) -> Publication:
        publication = Publication(**self.pub.model_dump(), rag_sha256=rag_hash, detail_sha256=detail_hash)
        if not self.db.execute("UPDATE releases SET rag_hash=?,detail_hash=? WHERE id=? AND rag_hash IS NULL",
                               (rag_hash, detail_hash, self.key)).rowcount:
            raise ValueError("release already bound")
        self.pub = publication
        return publication

    def evidence(self, refs: list[dict]) -> str:
        if not refs or any(not isinstance(ref, dict) or not ref for ref in refs):
            raise ValueError("empty evidence")
        payload = sorted({encode(ref) for ref in refs})
        bundle = sha256(encode(payload).encode()).hexdigest()
        if self.db.execute("INSERT INTO evidence VALUES(?,?) ON CONFLICT DO NOTHING", (self.key, bundle)).rowcount:
            for text in payload:
                digest = sha256(text.encode()).hexdigest()
                self.db.execute("INSERT INTO sources VALUES(?,?,?) ON CONFLICT(release,digest) DO NOTHING",
                                (self.key, digest, text))
                self.db.execute("INSERT INTO evidence_sources VALUES(?,?,?)", (self.key, bundle, digest))
        return bundle

    def entity(self, row: dict | sqlite3.Row) -> None:
        key = self.key, row["entity_id"]
        refs = self.evidence(json.loads(row["source_refs_json"]))
        self.db.execute("INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (*key, row["entity_type"], row["subcategory"], row["game_id"], row["identity_id"],
                         row["form_id"], row["identity_primary"], row["is_dlc"], row["description"],
                         row["verification_status"], refs))
        if not (row["name_zh"] or row["name_en"]):
            raise ValueError("no display name")
        for lang in ("zh", "en"):
            value = row["name_" + lang]
            if value:
                self.db.execute("INSERT INTO names VALUES(?,?,?,?,?,?)",
                                (*key, "display", lang, value, row[f"name_{lang}_normalized"] or value.casefold()))

    def import_entities(self, source: sqlite3.Connection) -> None:
        for row in source.execute("SELECT * FROM entities"):
            self.entity(row)
        self.db.executemany("INSERT INTO names VALUES(?,?,?,?,?,?)",
                            ((self.key, r["entity_id"], r["alias_type"], "und", r["alias"], r["normalized_alias"])
                             for r in source.execute("SELECT * FROM aliases")))

    def comparison_endpoint(self, entity: str, *, removed: bool = False) -> None:
        """Reserve an address only. The active catalogue supplies all player-visible labels."""
        if not isinstance(self.pub, Publication):
            raise ValueError("comparison endpoints require a bound publication")
        kind = "tombstone" if removed else "reference"
        proof = self.evidence([{"detail_sha256": self.pub.detail_sha256, "entity": entity, "kind": kind}])
        self.db.execute(
            """INSERT INTO entities(release,id,kind,subtype,primary_flag,verification,proof)
               VALUES(?,?,?,?,?,?,?)""", (self.key, entity, kind, kind, 0, "address_only", proof),
        )

    def comparison(self, row: sqlite3.Row, peer: Release) -> None:
        section = json.loads(row["section_json"])
        data = section["data"]
        if (data["dataset_id"], data["paired_dataset_id"]) != (self.pub.identity.dataset, peer.dataset):
            raise ValueError("wrong comparison owners")
        proof = self.evidence(section["source_refs"])
        self.db.execute("INSERT INTO legacy_comparisons VALUES(?,?,?,?,?,?,?,?,?)",
                        (self.key, row["entity_id"], release_id(peer), data["paired_entity_id"], data["status"],
                         encode(data["compared_dimensions"]), encode(data["diff_items"]), data["coverage_note"], proof))
        if peer.dataset == "eldenring" and data["paired_entity_id"]:
            self.db.execute("INSERT INTO correspondences VALUES(?,?,?,?,?,?)",
                            (self.key, row["entity_id"], release_id(peer), data["paired_entity_id"], "candidate", proof))

    def map(self, mapping: Mapping) -> None:
        mapping.validate_for(self.pub)
        if not mapping.original:
            if mapping.proof:
                mapping.proof.require(self.pub.identity)
            self.db.execute("INSERT INTO standalone_decisions VALUES(?,?,?,?)",
                            (self.key, mapping.target.entity, mapping.status,
                             self.evidence([mapping.proof.model_dump()]) if mapping.proof else None))
        if mapping.original and mapping.proof:
            self.db.execute("INSERT INTO correspondences VALUES(?,?,?,?,?,?)",
                            (self.key, mapping.target.entity, release_id(mapping.original.owner), mapping.original.entity,
                             mapping.status, self.evidence([mapping.proof.model_dump()])))

    def resolve(self, mapping: Mapping, local: list[Fact], base: list[Fact], rules: list[Inherit]) -> dict[Slot, Fact]:
        self.db.execute("SAVEPOINT resolve_fields")
        try:
            return self._resolve(mapping, local, base, rules)
        except Exception:
            self.db.execute("ROLLBACK TO resolve_fields")
            raise
        finally:
            self.db.execute("RELEASE resolve_fields")

    def _resolve(self, mapping: Mapping, local: list[Fact], base: list[Fact], rules: list[Inherit]) -> dict[Slot, Fact]:
        fields = effective(self.pub, mapping, local, base, rules)
        proofs = {rule.slot: rule.proof for rule in rules}
        self.map(mapping)
        for slot, fact in fields.items():
            owner = release_id(fact.address.owner)
            encoded = encode(slot.model_dump())
            value = encode(fact.value) if fact.value is not None else None
            if slot.route is not None and not self.db.execute(
                "SELECT 1 FROM routes WHERE release=? AND entity=? AND id=?",
                (self.key, mapping.target.entity, slot.route),
            ).fetchone():
                raise ValueError("missing target route")
            if slot in proofs:
                parent = self.db.execute(
                    "SELECT proof,state,value FROM resolved_fields WHERE release=? AND entity=? AND slot=?",
                    (owner, fact.address.entity, encoded),
                ).fetchone()
                expected = sha256(encode([encode(fact.evidence.model_dump())]).encode()).hexdigest()
                if not parent or tuple(parent) != (expected, fact.state, value):
                    raise ValueError("unbound inherited field")
                proof = parent[0]
                inherited = self.evidence([proofs[slot].model_dump()])
            else:
                proof = self.evidence([fact.evidence.model_dump()])
                inherited = None
            self.db.execute("INSERT INTO resolved_fields VALUES(?,?,?,?,?,?,?,?,?)",
                            (self.key, mapping.target.entity, encoded, fact.state, value,
                             owner, fact.address.entity, proof, inherited))
        return fields

    def icon(self, icon: Icon, links: set[str], path: Path) -> None:
        entities = {r[0] for r in self.db.execute("SELECT id FROM entities WHERE release=?", (self.key,))}
        icon.bind(self.pub.identity, entities, links)
        if sha256(path.read_bytes()).hexdigest() != icon.sha256:
            raise ValueError("icon digest mismatch")
        self.db.execute("INSERT INTO asset_files VALUES(?,?,?,?,?,?,?,?)",
                        (self.key, icon.asset, icon.kind, icon.sha256, icon.width, icon.height,
                         icon.alpha, self.evidence([icon.evidence.model_dump()])))
        self.db.executemany("INSERT INTO icon_links VALUES(?,?,?,?)",
                            ((self.key, entity, icon.asset, icon.kind) for entity in sorted(links)))
