"""Check entry reads across temporary changes to the mounted pair."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from tests.rag.release.test_wiki_recovery import SWORD, _mount, _release


pytestmark = pytest.mark.synthetic_contract
ROUTES = {
    "summary": ("/v1/entries/summary", "get_entities_many"),
    "legacy": (f"/v1/entities/{SWORD}", "get_legacy_entity"),
    "detail": (f"/v1/entries/{SWORD}/detail", "get_entry_detail"),
    "relations": (f"/v1/entries/{SWORD}/relations", "get_entry_graph"),
    "crafting": (f"/v1/entries/{SWORD}/crafting", "get_crafting_links"),
}


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    return _release(tmp_path_factory.mktemp("entry-lifecycle"), "new")


@pytest.mark.parametrize("route", ROUTES)
def test_entry_read_pins_both_readers_before_work_and_before_return(release, route):
    path, method = ROUTES[route]
    with _mount(release) as client:
        state = client.app.state
        search = state.search_service.repository
        detail = state.detail_projection_service.repository
        source = detail if route == "summary" else state.knowledge_facade
        read = getattr(source, method)

        def get():
            if route == "summary":
                return client.post(path, json={"entity_ids": [SWORD]})
            return client.get(path)

        assert get().status_code == 200
        for reader in (search, detail):
            manifest = reader._current_manifest
            with patch.dict(manifest, withdrawn=True), patch.object(source, method, wraps=read) as lookup:
                response = get()
                assert response.status_code == 503
                assert "no-store" in response.headers["cache-control"]
                lookup.assert_not_called()

            def change(*args, **kwargs):
                result = read(*args, **kwargs)
                manifest["options"] = dict(manifest.get("options", {}), revoked=True)
                return result

            with patch.dict(manifest), patch.object(source, method, side_effect=change) as lookup:
                response = get()
                lookup.assert_called()
                assert response.status_code == 503
                assert "no-store" in response.headers["cache-control"]
                assert "名刀月隐" not in response.text
            assert get().status_code == 200
