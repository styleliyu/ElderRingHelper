param(
    [ValidateRange(60, 86400)]
    [int]$InitialDelaySeconds = 3600,

    [ValidateRange(60, 86400)]
    [int]$RoundDelaySeconds = 1800
)

$ErrorActionPreference = 'Stop'
$archivePath = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = [System.IO.Path]::GetFullPath((Join-Path $archivePath '..\..'))
Set-Location -LiteralPath $archivePath
$env:PYTHONUTF8 = '1'

function Write-ProgressLog {
    param([string]$Message)
    Write-Output "$(Get-Date -Format o) $Message"
}

function Test-CrawlComplete {
    $config = Get-Content -Raw -Encoding UTF8 '.\scope.json' | ConvertFrom-Json
    $state = Get-Content -Raw -Encoding UTF8 (Join-Path $projectRoot 'data\state.json') | ConvertFrom-Json
    $manifest = Get-Content -Raw -Encoding UTF8 (Join-Path $projectRoot 'data\manifest.json') | ConvertFrom-Json

    foreach ($section in $config.scope.PSObject.Properties) {
        foreach ($rootTitle in $section.Value) {
            $rootState = $state.discovery.PSObject.Properties[$rootTitle]
            if ($null -eq $rootState -or -not $rootState.Value.done) {
                return $false
            }
        }
    }

    foreach ($page in $manifest.pages.PSObject.Properties) {
        if ($page.Value.status -in @('pending', 'error')) {
            return $false
        }
    }
    return $true
}

function Test-DiscoveryComplete {
    $config = Get-Content -Raw -Encoding UTF8 '.\scope.json' | ConvertFrom-Json
    $state = Get-Content -Raw -Encoding UTF8 (Join-Path $projectRoot 'data\state.json') | ConvertFrom-Json

    foreach ($section in $config.scope.PSObject.Properties) {
        foreach ($rootTitle in $section.Value) {
            $rootState = $state.discovery.PSObject.Properties[$rootTitle]
            if ($null -eq $rootState -or -not $rootState.Value.done) {
                return $false
            }
        }
    }
    return $true
}

Write-ProgressLog "Slow crawler started. Initial cooldown: $InitialDelaySeconds seconds."
Start-Sleep -Seconds $InitialDelaySeconds

python -m eldenring_crawler clear-stop --reason "User authorized adaptive low-rate collection after cooldown"
if ($LASTEXITCODE -ne 0) {
    Write-ProgressLog "Could not clear the initial stop lock. Exit code: $LASTEXITCODE."
    exit $LASTEXITCODE
}

$round = 0
while ($true) {
    $round++
    if (Test-DiscoveryComplete) {
        $crawlCommand = 'crawl'
    }
    elseif (($round % 2) -eq 1) {
        $crawlCommand = 'crawl'
    }
    else {
        $crawlCommand = 'discover'
    }

    Write-ProgressLog "Starting resumable $crawlCommand round $round."
    python -m eldenring_crawler $crawlCommand
    $crawlExitCode = $LASTEXITCODE
    Write-ProgressLog "Crawl round $round ended with exit code $crawlExitCode."

    if ($crawlExitCode -ne 0) {
        Write-ProgressLog 'Risk stop or runtime error received. The lock will not be cleared automatically.'
        exit $crawlExitCode
    }

    if (Test-CrawlComplete) {
        Write-ProgressLog 'All allowlisted pages have been crawled.'
        exit 0
    }

    Write-ProgressLog "Checkpoint is incomplete. Waiting $RoundDelaySeconds seconds before the next round."
    Start-Sleep -Seconds $RoundDelaySeconds
}
