"""Shared evidence models keep runtime compatibility without loading service composition."""
from __future__ import annotations

import subprocess
import sys


def test_answering_can_load_without_application_services():
    source = """
import sys
import elden_rag.answering
import elden_rag.answering.condition_gate
assert 'elden_rag.application' not in sys.modules
assert 'elden_rag.application.search_service' not in sys.modules
"""
    subprocess.run([sys.executable, "-c", source], check=True)


def test_search_and_route_contracts_keep_public_class_identity():
    from elden_rag.application import acquisition_search, search_service
    from elden_rag.domain import search
    from elden_rag.retrieval.route_query import RouteQuery

    for name in (
        "API_SCHEMA_VERSION", "EntityResponse", "EvidenceView", "ResultGroup", "ResultPreview",
        "ResultView", "SearchResponse",
    ):
        assert getattr(search_service, name) is getattr(search, name)
    assert acquisition_search.RouteQuery is RouteQuery
