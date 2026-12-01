param([ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Instance = 'default')

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts/Dev-Processes.ps1')
$stateFile = Get-DevStatePath $PSScriptRoot $Instance
if (!(Test-Path -LiteralPath $stateFile)) { return }
$runLock = [IO.File]::Open("$stateFile.lock", 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    foreach ($item in $state.processes) { Stop-RecordedDevProcess $item }
    Remove-Item -LiteralPath $stateFile -Force
    Write-Output "Stopped managed services for $Instance."
} finally { $runLock.Dispose() }
