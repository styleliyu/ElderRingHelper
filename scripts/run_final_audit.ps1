param(
    [Alias("SkipLocalFull")]
    [switch]$ReuseFrozenStageReports
)

$ErrorActionPreference = "Stop"

uv lock --check
uv run python -m compileall -q src tests/rag demo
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

uv run python -m demo.build_public_data
uv run elden-rag audit-release
uv run elden-rag audit-final
