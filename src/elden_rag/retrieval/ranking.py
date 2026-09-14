"""Versioned channel-local field weights for the P1 retrievers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any
import tomllib


class RankingConfigError(ValueError):
    """Raised for an incomplete or unsafe ranking configuration."""


@dataclass(frozen=True, slots=True)
class RankingConfig:
    schema_version: int
    config_version: str
    field_weights: tuple[tuple[str, float], ...]
    path: Path
    sha256: str
    fusion_weights: tuple[tuple[str, float], ...] = ()
    bm25_max_scan_rows: int = 200

    @classmethod
    def from_toml(cls, path: Path | str) -> "RankingConfig":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise RankingConfigError(f"invalid ranking config {config_path}: {exc}") from exc
        if raw.get("schema_version") != 1:
            raise RankingConfigError("ranking config schema_version must equal 1")
        config_version = raw.get("config_version")
        if not isinstance(config_version, str) or not config_version:
            raise RankingConfigError("ranking config config_version must be non-empty")
        values = raw.get("field_weights")
        if not isinstance(values, dict) or not values:
            raise RankingConfigError("field_weights must be a non-empty TOML table")
        parsed: dict[str, float] = {}
        for name, value in values.items():
            if not isinstance(name, str) or not name:
                raise RankingConfigError("field weight names must be non-empty strings")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RankingConfigError(f"field weight {name} must be numeric")
            if float(value) < 0:
                raise RankingConfigError(f"field weight {name} must not be negative")
            parsed[name] = float(value)
        raw_fusion = raw.get("fusion_weights", {})
        if raw_fusion is None:
            raw_fusion = {}
        if not isinstance(raw_fusion, dict):
            raise RankingConfigError("fusion_weights must be a TOML table")
        fusion: dict[str, float] = {}
        for name, value in raw_fusion.items():
            if not isinstance(name, str) or not name:
                raise RankingConfigError("fusion weight names must be non-empty strings")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RankingConfigError(f"fusion weight {name} must be numeric")
            if float(value) < 0:
                raise RankingConfigError(f"fusion weight {name} must not be negative")
            fusion[name] = float(value)
        raw_limits = raw.get("retrieval_limits", {})
        if not isinstance(raw_limits, dict):
            raise RankingConfigError("retrieval_limits must be a TOML table")
        bm25_max_scan_rows = raw_limits.get("bm25_max_scan_rows", 200)
        if (
            isinstance(bm25_max_scan_rows, bool)
            or not isinstance(bm25_max_scan_rows, int)
            or not 1 <= bm25_max_scan_rows <= 10000
        ):
            raise RankingConfigError("retrieval_limits.bm25_max_scan_rows must be 1..10000")
        return cls(
            schema_version=1,
            config_version=config_version,
            field_weights=tuple(sorted(parsed.items())),
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            fusion_weights=tuple(sorted(fusion.items())),
            bm25_max_scan_rows=bm25_max_scan_rows,
        )

    def weight(self, name: str, default: float = 0.0) -> float:
        return dict(self.field_weights).get(name, default)

    def fusion_weight(self, name: str, default: float = 0.0) -> float:
        """Return a cross-channel feature weight.

        Fusion weights are intentionally a separate namespace from channel
        field weights.  This prevents a BM25 or structured raw score from
        accidentally becoming comparable to an exact-index score.
        """

        return dict(self.fusion_weights).get(name, default)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.field_weights)


def load_ranking_config(path: Path | str) -> RankingConfig:
    return RankingConfig.from_toml(path)


def rank_candidates(candidates: Any) -> tuple[Any, ...]:
    """Sort fused candidates without importing fusion at module load time."""

    from elden_rag.retrieval.fusion import candidate_sort_key

    return tuple(sorted(tuple(candidates), key=candidate_sort_key))


__all__ = ["RankingConfig", "RankingConfigError", "load_ranking_config", "rank_candidates"]
