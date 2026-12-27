from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elden_rag.interfaces.catalog_routes import install_catalog_routes

PATH = "/v1/catalog/merchant-stock"


def _server(dataset: str):
    app = FastAPI()
    app.state.dataset_id = dataset
    app.state.entry_images = app.state.catalog_service = None
    install_catalog_routes(app)
    return app


@pytest.mark.parametrize("dataset", ["eldenring", "reforged-guide", "onimusha-guide"])
def test_stock_endpoint_is_available_only_for_a_bound_reforged_catalog(dataset):
    app = _server(dataset)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
        assert client.get(PATH).status_code == 404
        response = {
            "dataset_id": "reforged-guide", "build_id": "details-123", "search_build_id": "ranked-456",
            "shops": [{"entry": {"entity_id": "er:npc:reforged-guide-merchant-test"}}],
        }
        app.state.merchant_stock = response
        found = client.get(PATH)
        if dataset == "reforged-guide":
            assert found.status_code == 200
            assert found.json() == response
            assert client.get(PATH, headers={"Via": "edge"}).status_code == 404
            app.state.merchant_stock = {**response, "dataset_id": "other-guide"}
            assert client.get(PATH).status_code == 404
        else:
            assert found.status_code == 404
        assert client.post(PATH, json={}).status_code == 405
