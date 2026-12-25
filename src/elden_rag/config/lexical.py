"""Pinned FTS settings shared by the index builder and BM25 retriever."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import tomllib

from elden_rag.domain.tokenization import CANDIDATES, LexicalCandidate, get_candidate


class FTSConfigError(ValueError):
    """Raised when a lexical configuration is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class LexicalConfig:
    schema_version: int
    config_version: str
    selected_candidate: LexicalCandidate
    candidates: tuple[LexicalCandidate, ...]
    tokenizer: str
    index_title: bool
    benchmark_k: int
    cold_repetitions: int
    warm_repetitions: int
    path: Path
    sha256: str

    @classmethod
    def from_toml(cls, path: Path | str) -> "LexicalConfig":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise FTSConfigError(f"invalid lexical config {config_path}: {exc}") from exc
        if type(raw.get("schema_version")) is not int or raw["schema_version"] != 1:
            raise FTSConfigError("lexical config schema_version must equal 1")
        config_version = raw.get("config_version")
        if not isinstance(config_version, str) or not config_version:
            raise FTSConfigError("lexical config config_version must be non-empty")
        fts = raw.get("fts5")
        if not isinstance(fts, dict):
            raise FTSConfigError("fts5 must be a TOML table")
        tokenizer = fts.get("tokenizer")
        if tokenizer != "unicode61 remove_diacritics 0":
            raise FTSConfigError("only the pinned unicode61 tokenizer is supported")
        selected_id = raw.get("selected_candidate")
        if not isinstance(selected_id, str):
            raise FTSConfigError("selected_candidate must be a string")
        candidates_table = raw.get("candidates")
        if not isinstance(candidates_table, dict):
            raise FTSConfigError("candidates must be a TOML table")
        declared: list[LexicalCandidate] = []
        for candidate in CANDIDATES:
            entry = candidates_table.get(candidate.candidate_id)
            if not isinstance(entry, dict) or entry.get("strategy") != candidate.strategy:
                raise FTSConfigError(f"candidate {candidate.candidate_id} is missing or mismatched")
            declared.append(candidate)
        unknown = set(candidates_table) - {candidate.candidate_id for candidate in CANDIDATES}
        if unknown:
            raise FTSConfigError(f"unsupported candidate(s): {', '.join(sorted(unknown))}")
        if selected_id not in {candidate.candidate_id for candidate in declared}:
            raise FTSConfigError(f"selected_candidate is not one of the three candidates: {selected_id}")

        def positive_int(name: str, default: int) -> int:
            value = raw.get(name, default)
            if type(value) is not int or value < 1:
                raise FTSConfigError(f"{name} must be a positive integer")
            return value

        index_title = raw.get("index_title", True)
        if type(index_title) is not bool:
            raise FTSConfigError("index_title must be boolean")
        return cls(
            schema_version=1,
            config_version=config_version,
            selected_candidate=get_candidate(selected_id),
            candidates=tuple(declared),
            tokenizer=tokenizer,
            index_title=index_title,
            benchmark_k=positive_int("benchmark_k", 20),
            cold_repetitions=positive_int("cold_repetitions", 1),
            warm_repetitions=positive_int("warm_repetitions", 5),
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
        )


def load_lexical_config(path: Path | str) -> LexicalConfig:
    return LexicalConfig.from_toml(path)
