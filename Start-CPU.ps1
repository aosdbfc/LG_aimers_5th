[CmdletBinding()]
param(
    [ValidateSet("Start","Check","Stop","Logs")][string]$Action = "Start",
    [ValidateSet("qwen3:0.6b","qwen3:1.7b","qwen3:4b","qwen3:8b")][string]$Model = "qwen3:1.7b",
    [ValidateRange(1,100)][int]$Repeats = 1
)
$ErrorActionPreference = "Stop"
function Invoke-QualityCompose {
    & docker compose -p lg5cpu -f compose.yaml -f compose.agent.yaml -f compose.cpu.yaml @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed ($LASTEXITCODE). Check the output above." }
}
function New-LocalPassword {
    $bytes = New-Object byte[] 24
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace("-", "")
}
Push-Location $PSScriptRoot
$oldModel = $env:CPU_MODEL
try {
    $env:CPU_MODEL = $Model
    if (-not (Test-Path .env)) {
        if ($Action -ne "Start") { throw "Run Start first." }
        @("PGPASSWORD=$(New-LocalPassword)", "MINIO_ROOT_USER=manufacturing",
          "MINIO_ROOT_PASSWORD=$(New-LocalPassword)", "AGENT_DB_PASSWORD=$(New-LocalPassword)") |
          Set-Content -Path .env -Encoding ascii
    }
    if (-not (Select-String -Path .env -Pattern '^AGENT_DB_PASSWORD=' -Quiet)) {
        Add-Content -Path .env -Value ("`nAGENT_DB_PASSWORD=" + (New-LocalPassword)) -Encoding ascii
    }
    if ($Action -eq "Stop") { Invoke-QualityCompose down; return }
    if ($Action -eq "Logs") { Invoke-QualityCompose logs --tail 80 agent ollama; return }
    if (-not (Test-Path data/train.csv -PathType Leaf)) { throw "Place the original train.csv in data/ first." }
    if ($Action -eq "Start") {
        Invoke-QualityCompose config -q
        Invoke-QualityCompose up -d --wait postgres ollama
        Invoke-QualityCompose build pipeline agent cpu-check
        Invoke-QualityCompose run --rm --no-deps -e MINIO_ENDPOINT= pipeline python -m pipeline run
        Invoke-QualityCompose run --rm reader-init
        Invoke-QualityCompose exec -T ollama ollama pull $Model
        Invoke-QualityCompose up -d --wait agent
        Invoke-QualityCompose exec -T agent python -m quality_agent.smoke
        Write-Host "Open http://127.0.0.1:8081"
    } else {
        Invoke-QualityCompose run --rm cpu-check python -m quality_agent.cpu_check --repeats $Repeats
    }
} finally {
    $env:CPU_MODEL = $oldModel
    Pop-Location
}
