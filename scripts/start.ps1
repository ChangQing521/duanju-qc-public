#requires -version 5.1
[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = $repoRoot

# DyNet (used by the Qwen ASR package's nagisa tokenizer) cannot open its
# bundled model through a non-ASCII Windows path.  Keep the real project where
# it is, but run through an ASCII-only alias so model inference remains usable.
if ($repoRoot -match '[^\x00-\x7F]') {
    $runtimeAlias = Join-Path ([IO.Path]::GetPathRoot($repoRoot)) 'duanju-qc-runtime'
    if (-not (Test-Path -LiteralPath $runtimeAlias)) {
        New-Item -ItemType Junction -Path $runtimeAlias -Target $repoRoot | Out-Null
    }
    $aliasItem = Get-Item -LiteralPath $runtimeAlias
    if ($aliasItem.LinkType -ne 'Junction') {
        throw "ASCII runtime alias is not a junction: $runtimeAlias"
    }
    $runtimeRoot = $runtimeAlias
}

$backendRoot = Join-Path $runtimeRoot 'backend'
$venvPython = Join-Path $runtimeRoot '.venv\Scripts\python.exe'
$envFile = Join-Path $backendRoot '.env'
$logRoot = Join-Path $backendRoot 'logs'

if ($BackendOnly -and $FrontendOnly) {
    throw 'Use either -BackendOnly or -FrontendOnly, not both.'
}
if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "Project .venv is missing: $venvPython. Run .\scripts\setup.ps1 first."
}

function Import-DotEnv([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return }
    foreach ($line in Get-Content -LiteralPath $path -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
        if ($trimmed -notmatch '^(?<name>[A-Za-z_][A-Za-z0-9_]*)=(?<value>.*)$') { continue }
        $name = $Matches.name
        $value = $Matches.value.Trim()
        if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

Import-DotEnv $envFile
$backendPort = if ($env:QC_PORT) { [int]$env:QC_PORT } else { 8863 }
$env:QC_PORT = [string]$backendPort
$env:QC_PYTHON = $venvPython
if (-not $env:QC_DATA_DIR) {
    $env:QC_DATA_DIR = Join-Path $runtimeRoot 'backend\data'
}
if (-not $env:QC_BOUNDARY_PROVIDER) {
    $hanlpMarker = Join-Path $env:QC_DATA_DIR 'models\hanlp\tok\coarse_electra_small_20220616_012050'
    $env:QC_BOUNDARY_PROVIDER = if (Test-Path -LiteralPath $hanlpMarker) { 'hanlp' } else { 'jieba' }
}

$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $BackendOnly -and -not $npmCommand) {
    throw 'npm.cmd was not found. Install Node.js 20+ first.'
}

function Assert-PortAvailable([int]$Port, [string]$Service) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0) {
        $ownerIds = ($listeners.OwningProcess | Sort-Object -Unique) -join ', '
        throw "$Service port $Port is already in use (PID: $ownerIds). Stop the existing service before starting another instance."
    }
}

# Check before launching either service or overwriting the existing logs.
if (-not $FrontendOnly) { Assert-PortAvailable -Port $backendPort -Service 'Backend' }
if (-not $BackendOnly) { Assert-PortAvailable -Port 5173 -Service 'Frontend' }

if ($BackendOnly) {
    Push-Location $backendRoot
    try { & $venvPython 'start.py' } finally { Pop-Location }
    exit $LASTEXITCODE
}

if ($FrontendOnly) {
    Push-Location $repoRoot
    try { & $npmCommand.Source '--prefix' (Join-Path $repoRoot 'frontend-vue') 'run' 'dev' '--' '--host' '127.0.0.1' } finally { Pop-Location }
    exit $LASTEXITCODE
}

New-Item -ItemType Directory -Force -Path $logRoot | Out-Null
$backendOut = Join-Path $logRoot 'startup-backend.out.log'
$backendErr = Join-Path $logRoot 'startup-backend.err.log'
$frontendOut = Join-Path $logRoot 'startup-frontend.out.log'
$frontendErr = Join-Path $logRoot 'startup-frontend.err.log'
$backendHealthUrl = "http://127.0.0.1:$backendPort/health"

function Wait-ForBackendReady {
    param(
        [Parameter(Mandatory = $true)][System.Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][string]$HealthUrl,
        [int]$TimeoutSeconds = 60
    )

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($Process.HasExited) {
            throw "Backend exited before becoming ready; see $backendErr"
        }
        try {
            $response = Invoke-RestMethod -Uri $HealthUrl -Method Get -TimeoutSec 2
            if ($response.status -eq 'healthy') {
                return
            }
        } catch {
            # Importing the media/AI stack can take several seconds. Keep
            # waiting until the health endpoint is available or times out.
        }
        Start-Sleep -Milliseconds 250
    }

    throw "Backend did not become ready within $TimeoutSeconds seconds; see $backendErr"
}

$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath $venvPython -ArgumentList @('start.py') -WorkingDirectory $backendRoot -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr -WindowStyle Hidden -PassThru
    Write-Host "Waiting for backend: $backendHealthUrl"
    Wait-ForBackendReady -Process $backendProcess -HealthUrl $backendHealthUrl

    $frontendProcess = Start-Process -FilePath $npmCommand.Source -ArgumentList @('--prefix', (Join-Path $repoRoot 'frontend-vue'), 'run', 'dev', '--', '--host', '127.0.0.1') -WorkingDirectory $repoRoot -RedirectStandardOutput $frontendOut -RedirectStandardError $frontendErr -WindowStyle Hidden -PassThru

    Write-Host 'Subtitle QC has started.' -ForegroundColor Green
    Write-Host "Backend: http://127.0.0.1:$backendPort"
    Write-Host 'Frontend: http://127.0.0.1:5173'
    Write-Host "Backend log: $backendOut"
    Write-Host "Frontend log: $frontendOut"
    Write-Host 'Press Ctrl+C to stop both services.'
    if (-not $NoBrowser) { Write-Host 'Open http://127.0.0.1:5173 in a browser.' }

    while (-not $backendProcess.HasExited -and -not $frontendProcess.HasExited) {
        Start-Sleep -Seconds 1
    }
    if ($backendProcess.HasExited) { throw "Backend exited; see $backendErr" }
    if ($frontendProcess.HasExited) { throw "Frontend exited; see $frontendErr" }
} finally {
    foreach ($process in @($frontendProcess, $backendProcess)) {
        if ($null -ne $process -and -not $process.HasExited) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
