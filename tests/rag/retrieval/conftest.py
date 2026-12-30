"""Keep local vector collections under pytest's isolated base directory."""

from pathlib import Path

import pytest


@pytest.fixture
def qdrant_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # Qdrant appends the full versioned collection ID and SQLite journal name.
    # Leave room on Windows even when --basetemp includes the run identifier.
    return tmp_path_factory.mktemp("q")
