import hashlib
import sqlite3

import pytest

from elden_rag.domain.dataset import Address, Evidence, Icon, Mapping, Publication, Release
from elden_rag.ingest.knowledge import Writer, create_store


def writer(db, name="eldenring", baseline=None):
    owner = Release(game="eldenring", dataset=name, release="1")
    result = Writer(db, Publication(identity=owner, baseline=baseline, scope="overlay" if baseline else "excerpt",
                                   languages=("zh",), label_en=name, rag_sha256="a"*64, detail_sha256="b"*64))
    for entity in ["one", "two"]:
        result.entity(dict(entity_id=entity, entity_type="weapon", subcategory="weapon", game_id=entity,
                           name_zh="同名", name_en=None, name_zh_normalized=None, identity_id=None, form_id=None,
                           identity_primary=0, is_dlc=None, description=None, verification_status="test",
                           source_refs_json='[{"revision":"1"}]'))
    return result


def proof(w):
    return Evidence(owner=w.pub.identity, source="review", revision="1", locator="row", license="test",
                    uses=("local", "display"), reviewed=True)


def test_reviewed_split_and_merge_and_release_isolation(tmp_path):
    with create_store(tmp_path / "db") as db:
        base = writer(db)
        for name in ["first", "second"]:
            mod = writer(db, name, base.pub.identity)
            for a, b in [("one", "one"), ("one", "two"), ("two", "one")]:
                mod.map(Mapping(target=Address(owner=mod.pub.identity, entity=a),
                                original=Address(owner=base.pub.identity, entity=b), status="matched", proof=proof(mod)))
            with pytest.raises(sqlite3.IntegrityError):
                mod.map(Mapping(target=Address(owner=mod.pub.identity, entity="one"), status="new", proof=proof(mod)))
        assert db.execute("SELECT count(*) FROM correspondences WHERE original='one'").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM ambiguous_primaries").fetchone()[0] == 0


def test_resource_binding_and_store_exclusivity(tmp_path):
    path = tmp_path / "db"
    file = tmp_path / "sample"
    file.write_bytes(b"sample")
    with create_store(path) as db:
        w = writer(db)
        icon = Icon(asset="icon", kind="original", width=1, height=1, alpha=True,
                    sha256=hashlib.sha256(file.read_bytes()).hexdigest(), evidence=proof(w))
        w.icon(icon, {"one", "two"}, file)
        file.write_bytes(b"changed")
        with pytest.raises(ValueError, match="digest"):
            w.icon(icon, {"one"}, file)
        assert db.execute("SELECT count(*) FROM icon_links").fetchone()[0] == 2
    with pytest.raises(FileExistsError), create_store(path):
        pass
