<#
.SYNOPSIS
  Re-copy the design system from the portal into this template (D-006 interim step).

.DESCRIPTION
  Replaces app\static\ui\ and app\templates\ui\ with the portal's copies and writes
  app\static\ui\UI_VERSION.

  Since template v0.2.0 (HUD-lite, P:D-033) the template's copy is newer than the
  portal's, so running this would undo HUD-lite. It refuses unless you pass -Force,
  until P:R-021 settles which copy is the source. Apps never edit these folders. When roblemon-ui (R-009)
  exists, delete both folders and this script and add one dependency instead.

.EXAMPLE
  .\scripts\sync-ui.ps1                       # portal at ..\roblemon-portal
  .\scripts\sync-ui.ps1 -Portal D:\code\roblemon-portal
#>
param(
    [string]$Portal = (Join-Path $PSScriptRoot "..\..\roblemon-portal"),
    [switch]$Force
)
$ErrorActionPreference = "Stop"
if (-not $Force) {
    throw "The template's design system (HUD-lite, P:D-033) is newer than the portal's; syncing would undo it. See P:R-021, or pass -Force."
}
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$src = Resolve-Path $Portal

foreach ($part in @("static\ui", "templates\ui")) {
    $from = Join-Path $src "app\$part"
    $to = Join-Path $root "app\$part"
    if (-not (Test-Path $from)) { throw "Not found: $from" }
    if (Test-Path $to) { Remove-Item $to -Recurse -Force }
    Copy-Item $from $to -Recurse
    Write-Host "copied $from -> $to"
}

$commit = (git -C $src rev-parse --short HEAD 2>$null)
if (-not $commit) { $commit = "unknown" }
$stamp = "portal-$(Get-Date -Format yyyy-MM-dd)-$commit"
Set-Content -Path (Join-Path $root "app\static\ui\UI_VERSION") -Value $stamp -NoNewline
Write-Host "UI_VERSION = $stamp. Run the tests: the CSP hash in app\security.py must still match ui\base.html."
