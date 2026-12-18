param(
    [switch]$Fast
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$projectPython = Join-Path $repoRoot '.venv\Scripts\python.exe'
$npmExecutable = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
$nodeExecutable = (Get-Command node.exe -ErrorAction SilentlyContinue).Source

if (-not (Test-Path -LiteralPath $projectPython)) {
    throw "Project .venv is missing: $projectPython. Run .\scripts\setup.ps1 first."
}
if (-not $npmExecutable) {
    throw 'npm.cmd is missing. Install Node.js 20+ first.'
}
if (-not $nodeExecutable) {
    throw 'node.exe is missing. Install Node.js 20+ first.'
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$WorkingDirectory = $repoRoot
    )

    Write-Host ("> {0} {1}" -f $FilePath, ($ArgumentList -join ' ')) -ForegroundColor Cyan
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

if (-not $Fast) {
    Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'pytest', 'backend/tests', 'backend/qc/agents/tests', 'scripts/tests', '-q')
}

Invoke-Checked -FilePath $npmExecutable -ArgumentList @('--prefix', 'frontend-vue', 'run', 'build')
Invoke-Checked -FilePath $projectPython -ArgumentList @('scripts/check_contracts.py')
Invoke-Checked -FilePath $nodeExecutable -ArgumentList @('--check', 'com.duanju.subtitleqc/main.js') -WorkingDirectory (Join-Path $repoRoot 'resolve-subtitle-qc')
Invoke-Checked -FilePath $nodeExecutable -ArgumentList @('--test', 'tests/audio.test.js', 'tests/backend.test.js', 'tests/episode-matching.test.js', 'tests/ipc.test.js', 'tests/media-pool.test.js', 'tests/project.test.js', 'tests/render.test.js', 'tests/scan.test.js', 'tests/subtitle-export.test.js', 'tests/subtitle-import.test.js', 'tests/tail.test.js', 'tests/timecode.test.js', 'tests/timeline.test.js', 'tests/ui-shell.test.js') -WorkingDirectory (Join-Path $repoRoot 'resolve-subtitle-qc')
Invoke-Checked -FilePath $projectPython -ArgumentList @('-m', 'pytest', 'tests/test_input_helper.py', '-q') -WorkingDirectory (Join-Path $repoRoot 'resolve-subtitle-qc')

Write-Host 'All verification checks passed.' -ForegroundColor Green
