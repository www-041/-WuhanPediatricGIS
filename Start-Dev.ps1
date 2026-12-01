param(
    [ValidateRange(1, 65535)][int]$ApiPort = 8001,
    [ValidateRange(1, 65535)][int]$WebPort = 5174,
    [ValidateRange(1, 65535)][int]$AnalysisPort = 8766,
    [ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Instance = 'default',
    [switch]$SkipAnalysis
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts/Dev-Processes.ps1')
$root = $PSScriptRoot
$stateFile = Get-DevStatePath $root $Instance
$python = Join-Path $root '.venv/Scripts/python.exe'
$frontend = Join-Path $root 'frontend'
$node = (Get-Command node -ErrorAction Stop).Source
if (!(Test-Path $python) -or !(Test-Path (Join-Path $frontend 'node_modules/vite/bin/vite.js'))) {
    throw 'Install Python and npm dependencies first. See docs/DEVELOPMENT_GUIDE.md.'
}
$ports = @($ApiPort, $WebPort, $AnalysisPort)
if (@($ports | Select-Object -Unique).Count -ne 3) { throw 'Choose three distinct service ports.' }
$ports | ForEach-Object { Assert-DevPortFree $_ }

$logDir = Join-Path $root "outputs/dev/$Instance-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $logDir | Out-Null
$lockFile = "$stateFile.lock"
$runLock = [IO.File]::Open($lockFile, 'OpenOrCreate', 'ReadWrite', 'None')
$records = [Collections.Generic.List[object]]::new()
$prior = @{}
$stateOwned = $false

function Start-ManagedService($Name, $Executable, $Arguments, $Directory) {
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $Directory -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir "$Name.log") -RedirectStandardError (Join-Path $logDir "$Name.error.log")
    $records.Add(@{ name = $Name; pid = $process.Id; start_time = $process.StartTime.ToUniversalTime().ToString('o') })
    @{ log_directory = $logDir; processes = $records.ToArray() } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $stateFile -Encoding utf8
}

function Wait-DevService($Url, [scriptblock]$Check, [string]$Name) {
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        try {
            if (& $Check (Invoke-RestMethod -Uri $Url -TimeoutSec 2)) { return $true }
        } catch { }
        if ($Name -and !(Get-RecordedDevProcess ($records | Where-Object name -eq $Name))) { break }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    return $false
}

try {
    if (Test-Path -LiteralPath $stateFile) {
        $current = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
        foreach ($item in $current.processes) {
            if (Get-RecordedDevProcess $item) { throw "Instance $Instance is already running. Use Stop-Dev.ps1 first." }
        }
    }
    $stateOwned = $true
    foreach ($entry in @{
        WPGIS_PROJECT_ROOT = $root; WPGIS_API_PORT = "$ApiPort"; VITE_PORT = "$WebPort"
        WPGIS_ANALYSIS_PORT = "$AnalysisPort"; WPGIS_ANALYSIS_MANAGED = '1'; PYTHONIOENCODING = 'utf-8'
    }.GetEnumerator()) {
        $prior[$entry.Key] = [Environment]::GetEnvironmentVariable($entry.Key, 'Process')
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
    }
    Start-ManagedService 'backend' $python @('-m', 'uvicorn', 'backend.wpgis_api.main:app', '--host', '127.0.0.1', '--port', "$ApiPort") $root
    if (!(Wait-DevService "http://127.0.0.1:$ApiPort/api/health" { param($r) $r.service -eq 'wpgis-api' } 'backend')) {
        throw "Business API unavailable. Check $logDir."
    }
    $analysisReady = $false
    if (!$SkipAnalysis) {
        try {
            & $python -c 'import matplotlib, shapely, pyproj, shapefile' 2> (Join-Path $logDir 'analysis.dependencies.log')
            if ($LASTEXITCODE) { throw 'Install analysis/spatial_analysis/requirements.txt in the project venv.' }
            Start-ManagedService 'analysis' $python @('-B', 'scripts/workbench.py', '--port', "$AnalysisPort") (Join-Path $root 'analysis/spatial_analysis')
            $analysisReady = Wait-DevService "http://127.0.0.1:$AnalysisPort/api/session" { param($r) $r.token -and $null -ne $r.state } 'analysis'
        } catch { Write-Warning "Spatial service startup error: $($_.Exception.Message)" }
        if (!$analysisReady) { Write-Warning "Spatial service unavailable. The business API and WebGIS can still run. Check $logDir." }
    }
    Start-ManagedService 'frontend' $node @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', "$WebPort", '--strictPort') $frontend
    $web = "http://127.0.0.1:$WebPort"
    if (!(Wait-DevService "$web/api/health" { param($r) $r.service -eq 'wpgis-api' } 'frontend')) {
        throw "WebGIS or its API proxy is unavailable. Check $logDir."
    }
    if ($analysisReady -and !(Wait-DevService "$web/spatial-analysis/api/session" { param($r) $r.token -and $null -ne $r.state } 'frontend')) {
        Write-Warning 'The spatial proxy is unavailable. The business API remains connected.'
    }
    Write-Output "WebGIS: $web"
    Write-Output "API docs: http://127.0.0.1:$ApiPort/docs"
    if ($analysisReady) { Write-Output "Spatial analysis: http://127.0.0.1:$AnalysisPort" }
    Write-Output "Logs: $logDir"
    Write-Output "Stop: .\Stop-Dev.ps1 -Instance $Instance"
} catch {
    foreach ($item in $records) { Stop-RecordedDevProcess $item }
    if ($stateOwned -and (Test-Path -LiteralPath $stateFile)) { Remove-Item -LiteralPath $stateFile -Force }
    throw
} finally {
    foreach ($key in $prior.Keys) { [Environment]::SetEnvironmentVariable($key, $prior[$key], 'Process') }
    $runLock.Dispose()
}
