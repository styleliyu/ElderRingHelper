param(
    [Alias("SkipLocalFull")]
    [switch]$ReuseFrozenStageReports
)

$ErrorActionPreference = "Stop"

# Historical P1/P3 stage replay, not the current deployment gate.

uv lock --check
uv run python -m compileall -q src tests/rag
uv run pytest -q

if (-not $ReuseFrozenStageReports) {
    uv run elden-rag evaluate `
        --suite evals/p1/acceptance.jsonl `
        --build p1-4529453fc01e697b
}
else {
    $RequiredReports = @(
        "artifacts/rag/p1-4529453fc01e697b/reports/p1-evaluation.json",
        "artifacts/rag/p1-4529453fc01e697b/reports/p2-final-audited-v3.json",
        "artifacts/rag/p1-4529453fc01e697b/reports/p2_4-dev-r2.json",
        "artifacts/rag/p1-4529453fc01e697b/reports/p2_4-performance-r2.json"
    )
    foreach ($Report in $RequiredReports) {
        if (-not (Test-Path -LiteralPath $Report -PathType Leaf)) {
            throw "ReuseFrozenStageReports requires existing ignored report: $Report"
        }
    }
}

uv run elden-rag audit-public-fixtures
uv run elden-rag audit-final
