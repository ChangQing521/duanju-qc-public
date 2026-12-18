#requires -version 5.1
[CmdletBinding()]
param(
    [ValidateSet('3.11', '3.12')]
    [string]$PythonVersion = '3.12',
    [string]$TorchIndexUrl = 'https://download.pytorch.org/whl/cu124',
    [switch]$SkipFrontend
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$toolingRoot = Join-Path $repoRoot '.tooling'
$uvCacheRoot = Join-Path $toolingRoot 'uv-cache'
$pipCacheRoot = Join-Path $toolingRoot 'pip-cache'
$npmCacheRoot = Join-Path $toolingRoot 'npm-cache'
New-Item -ItemType Directory -Force -Path $toolingRoot, $uvCacheRoot, $pipCacheRoot, $npmCacheRoot | Out-Null
if (-not $env:UV_CACHE_DIR) { $env:UV_CACHE_DIR = $uvCacheRoot }
if (-not $env:PIP_CACHE_DIR) { $env:PIP_CACHE_DIR = $pipCacheRoot }
$venvPath = Join-Path $repoRoot '.venv'
$projectPython = Join-Path $venvPath 'Scripts\python.exe'

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$WorkingDirectory = $repoRoot
    )

    Write-Host "> $FilePath $($ArgumentList -join ' ')" -ForegroundColor Cyan
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw ('Command failed with exit code {0}: {1} {2}' -f $LASTEXITCODE, $FilePath, ($ArgumentList -join ' '))
        }
    } finally {
        Pop-Location
    }
}

$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
$pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if (-not (Test-Path -LiteralPath $projectPython)) {
    if ($uvCommand) {
        Invoke-Checked -FilePath $uvCommand.Source -ArgumentList @('venv', $venvPath, '--python', $PythonVersion)
    } elseif ($pythonLauncher) {
        Invoke-Checked -FilePath $pythonLauncher.Source -ArgumentList @("-$PythonVersion", '-m', 'venv', $venvPath)
    } else {
        throw 'uv or the Python Launcher was not found; cannot create the project .venv.'
    }
}

if (-not (Test-Path -LiteralPath $projectPython)) {
    throw "Project Python creation failed: $projectPython"
}

if ($uvCommand) {
    Invoke-Checked -FilePath $uvCommand.Source -ArgumentList @(
        'pip', 'install', '--python', $projectPython,
        '--index-url', $TorchIndexUrl,
        'torch==2.6.0+cu124', 'torchaudio==2.6.0+cu124'
    )
    Invoke-Checked -FilePath $uvCommand.Source -ArgumentList @(
        'pip', 'install', '--python', $projectPython,
        '-r', (Join-Path $repoRoot 'backend\requirements.txt')
    )
    Invoke-Checked -FilePath $uvCommand.Source -ArgumentList @(
        'pip', 'install', '--python', $projectPython, '--no-deps',
        'qwen-tts==0.1.1'
    )
} else {
    Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'ensurepip', '--upgrade')
    Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'pip', 'install', '--upgrade', 'pip')
    Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'pip', 'install', '-r', (Join-Path $repoRoot 'backend\requirements.txt'))
    Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'pip', 'install', '--no-deps', 'qwen-tts==0.1.1')
    Write-Warning 'uv was not used, so CUDA Torch is not guaranteed. Install uv and run setup.ps1 again for GPU support.'
}

if (-not $SkipFrontend) {
    $npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npmCommand) {
        throw 'npm.cmd was not found. Install Node.js 20+ first.'
    }
    Invoke-Checked -FilePath $npmCommand.Source -ArgumentList @('--prefix', (Join-Path $repoRoot 'frontend-vue'), 'ci', '--cache', $npmCacheRoot, '--no-audit', '--no-fund')
}

Write-Host "Environment ready: $projectPython" -ForegroundColor Green
Write-Host 'Next: powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1' -ForegroundColor Green
