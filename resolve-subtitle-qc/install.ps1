#requires -version 5.1
[CmdletBinding()]
param(
    [switch]$SkipResolveCheck
)

$ErrorActionPreference = 'Stop'

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Administrator)) {
    $arguments = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $PSCommandPath))
    if ($SkipResolveCheck) { $arguments += '-SkipResolveCheck' }
    $proc = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $arguments -Wait -PassThru
    exit $proc.ExitCode
}

$source = Join-Path $PSScriptRoot 'com.duanju.subtitleqc'
$helpersSource = Join-Path $PSScriptRoot 'helpers'
$resolveRoot = Join-Path $env:ProgramData 'Blackmagic Design\DaVinci Resolve\Support'
$destinationRoot = Join-Path $resolveRoot 'Workflow Integration Plugins'
$backupRoot = Join-Path $PSScriptRoot 'backups'
$nodeSource = Join-Path $resolveRoot 'Developer\Workflow Integrations\Examples\SamplePlugin\WorkflowIntegration.node'
$destination = Join-Path $destinationRoot 'com.duanju.subtitleqc'
$staging = Join-Path $destinationRoot '.com.duanju.subtitleqc.installing'
$backup = Join-Path $backupRoot ('com.duanju.subtitleqc.backup-{0}' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
$resolveRunning = [bool](Get-Process -Name 'Resolve' -ErrorAction SilentlyContinue)

if (-not (Test-Path -LiteralPath $source)) { throw "Plugin source is missing: $source" }
if (-not (Test-Path -LiteralPath $helpersSource)) { throw "Plugin helpers are missing: $helpersSource" }
if (-not (Test-Path -LiteralPath $nodeSource)) { throw "Resolve Workflow Integration SDK not found: $nodeSource" }
if (-not $SkipResolveCheck -and $resolveRunning) {
    throw 'Close DaVinci Resolve Studio before installing the plugin, then run this script again.'
}

New-Item -ItemType Directory -Force -Path $destinationRoot | Out-Null
New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null

# Resolve keeps WorkflowIntegration.node open while it is running. In that
# explicitly requested mode, update the web/main-process files in place and
# retain the loaded SDK binary until Resolve is restarted.
if ($SkipResolveCheck -and $resolveRunning) {
    if (Test-Path -LiteralPath $destination) {
        Copy-Item -LiteralPath $destination -Destination $backup -Recurse -Force
    } else {
        New-Item -ItemType Directory -Path $destination | Out-Null
    }
    Get-ChildItem -LiteralPath $source -Force | Copy-Item -Destination $destination -Recurse -Force

    # Remove superseded Vite bundles after copying the current package. Keep
    # the SDK binary, image assets, and the complete installation backup.
    $installedAssets = Join-Path $destination 'assets'
    $sourceAssets = Join-Path $source 'assets'
    foreach ($assetRoot in @($installedAssets, (Join-Path $installedAssets 'assets'))) {
        if (-not (Test-Path -LiteralPath $assetRoot -PathType Container)) { continue }
        $directory = Get-Item -LiteralPath $assetRoot -Force
        if ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) { break }
        $relative = $assetRoot.Substring($installedAssets.Length).TrimStart('\')
        $currentAssets = if ($relative) { Join-Path $sourceAssets $relative } else { $sourceAssets }
        Get-ChildItem -LiteralPath $assetRoot -File -Force |
            Where-Object { $_.Name -match '^index-[A-Za-z0-9_-]+\.(js|css)$' } |
            ForEach-Object {
                if (-not (Test-Path -LiteralPath (Join-Path $currentAssets $_.Name) -PathType Leaf)) {
                    Remove-Item -LiteralPath $_.FullName -Force
                }
            }
    }

    $helpersDestination = Join-Path $destination 'helpers'
    New-Item -ItemType Directory -Force -Path $helpersDestination | Out-Null
    Get-ChildItem -LiteralPath $helpersSource -Force | Copy-Item -Destination $helpersDestination -Recurse -Force
    $installedNode = Join-Path $destination 'WorkflowIntegration.node'
    if (-not (Test-Path -LiteralPath $installedNode)) {
        Copy-Item -LiteralPath $nodeSource -Destination $installedNode -Force
    }
    $nestedStaging = Join-Path $destination '.com.duanju.subtitleqc.installing'
    if (Test-Path -LiteralPath $nestedStaging) {
        $resolvedDestination = [IO.Path]::GetFullPath($destination).TrimEnd('\')
        $resolvedNested = [IO.Path]::GetFullPath($nestedStaging)
        if (-not $resolvedNested.StartsWith($resolvedDestination + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove unexpected staging path: $resolvedNested"
        }
        Remove-Item -LiteralPath $resolvedNested -Recurse -Force
    }
    Write-Host "Installed in place while Resolve is running: $destination" -ForegroundColor Green
    if (Test-Path -LiteralPath $backup) { Write-Host "Backup: $backup" -ForegroundColor Yellow }
    Write-Host 'Close and reopen the 剧灵 plugin window to load the updated UI. Restart Resolve later to reload the SDK binary.'
    exit 0
}

Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $staging | Out-Null

try {
    Get-ChildItem -LiteralPath $source -Force | Copy-Item -Destination $staging -Recurse -Force
    Copy-Item -LiteralPath $helpersSource -Destination (Join-Path $staging 'helpers') -Recurse -Force
    Copy-Item -LiteralPath $nodeSource -Destination (Join-Path $staging 'WorkflowIntegration.node') -Force

    if (Test-Path -LiteralPath $destination) {
        Move-Item -LiteralPath $destination -Destination $backup -Force
    }
    Move-Item -LiteralPath $staging -Destination $destination -Force
} catch {
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    if (-not (Test-Path -LiteralPath $destination) -and (Test-Path -LiteralPath $backup)) {
        Move-Item -LiteralPath $backup -Destination $destination -Force
    }
    throw
}

Write-Host "Installed: $destination" -ForegroundColor Green
if (Test-Path -LiteralPath $backup) { Write-Host "Backup: $backup" -ForegroundColor Yellow }
Write-Host 'Start DaVinci Resolve Studio, then open Workspace > Workflow Integrations > 剧灵.'
