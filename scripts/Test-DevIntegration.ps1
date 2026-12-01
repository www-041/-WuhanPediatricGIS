param([switch]$SkipExport)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Dev-Processes.ps1')
$instance = "smoke-$([guid]::NewGuid().ToString('N'))"
$listeners = @(1..3 | ForEach-Object { [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0) })
try {
    $listeners | ForEach-Object { $_.Start() }
    $api, $web, $analysis = @($listeners | ForEach-Object { $_.LocalEndpoint.Port })
} finally { $listeners | ForEach-Object { $_.Stop() } }
$base = "http://127.0.0.1:$web"
$spatial = "$base/spatial-analysis"
$previous = $env:WPGIS_REAL_DATA_DIR
$previousSynthetic = $env:WPGIS_TEST_DATA_DIR
$env:WPGIS_REAL_DATA_DIR = Join-Path $root "outputs/dev/$instance-no-real-data"
$env:WPGIS_TEST_DATA_DIR = Join-Path $root 'data/test'

function Assert-Equal($Actual, $Expected, $Description) {
    if ($Actual -ne $Expected) { throw "$Description expected $Expected but received $Actual" }
}

function Post-Json($Url, $Body, $Headers = @{}) {
    Invoke-RestMethod -Uri $Url -Method Post -ContentType 'application/json' -Body ($Body | ConvertTo-Json -Depth 10) -Headers $Headers -TimeoutSec 45
}

try {
    & (Join-Path $root 'Start-Dev.ps1') -ApiPort $api -WebPort $web -AnalysisPort $analysis -Instance $instance
    Assert-Equal (Invoke-WebRequest $base -TimeoutSec 5).StatusCode 200 'WebGIS'
    Assert-Equal (Invoke-RestMethod "$base/api/data/status" -TimeoutSec 5).state 'pending' 'Formal data'
    foreach ($time in '14:00','21:00') {
        $expected = if ($time -eq '14:00') { 300 } else { 180 }
        $result = Post-Json "$base/api/coverage/calculate" @{ mode='synthetic_demo'; time=$time; threshold_m=3000 }
        Assert-Equal $result.data_label 'SYNTHETIC_TEST_ONLY' 'Coverage label'
        Assert-Equal $result.summary.covered_population $expected "Coverage $time"
    }
    $expected = @(180,280,300)
    foreach ($k in 0..2) {
        $result = Post-Json "$base/api/optimization/solve" @{ mode='synthetic_demo'; k=$k; threshold_m=3000 }
        Assert-Equal $result.summary.optimized_population $expected[$k] "Optimization K=$k"
    }
    $session = Invoke-RestMethod "$spatial/api/session" -TimeoutSec 5
    $headers = @{ 'X-Workbench-Token' = $session.token }
    $demo = Post-Json "$spatial/api/demo" @{} $headers
    Assert-Equal $demo.label 'SYNTHETIC_TEST_ONLY' 'Spatial label'
    Assert-Equal $demo.version $result.dataset_version 'Spatial and API fixture version'
    Assert-Equal $demo.threshold_m 3000 'Spatial threshold'
    Assert-Equal $demo.k 1 'Spatial K'
    Assert-Equal $demo.grid_count 5 'Spatial grid count'
    foreach ($class in 'baseline','gained','still_uncovered') {
        if ($class -notin @($demo.grids.properties.optimization_class)) { throw "Missing map class: $class" }
    }
    $fixture = Join-Path $root 'analysis/spatial_analysis'
    $bundle = @{
        config = Get-Content (Join-Path $fixture 'demo_config.json') -Raw | ConvertFrom-Json
        metadata = Get-Content (Join-Path $fixture 'demo_input/metadata.json') -Raw | ConvertFrom-Json
        grid = Get-Content (Join-Path $fixture 'demo_input/abstract_grids.geojson') -Raw | ConvertFrom-Json
        facilities = Get-Content (Join-Path $fixture 'demo_input/abstract_facilities.geojson') -Raw | ConvertFrom-Json
        comparison = Post-Json "$base/api/analysis/download?format=json" @{ mode='synthetic_demo'; thresholds_m=@(3000,5000); k_values=@(0,1,2) }
    }
    $joined = Post-Json "$spatial/api/import" $bundle $headers
    Assert-Equal $joined.coverage.'21:00'.covered_population 180 'Imported night coverage'
    Assert-Equal $joined.optimization.optimized_population 280 'Imported K=1 optimization'
    $bundle.config.grid.dataset_version = 'mismatched-fixture-version'
    try {
        Post-Json "$spatial/api/import" $bundle $headers | Out-Null
        throw 'Spatial import accepted a mixed version.'
    } catch {
        if (!$_.Exception.Response -or [int]$_.Exception.Response.StatusCode -ne 422) { throw }
    }
    $active = Invoke-RestMethod "$spatial/api/session" -TimeoutSec 5
    Assert-Equal $active.state.revision $joined.revision 'Rejected import preserves the current dataset'
    if (!$SkipExport) {
        $export = Post-Json "$spatial/api/export" @{ expected_revision=$joined.revision } $headers
        $download = Invoke-WebRequest "$spatial$($export.download_url)" -TimeoutSec 20
        Assert-Equal $download.StatusCode 200 'Spatial ZIP download'
        $archive = [IO.Compression.ZipArchive]::new([IO.MemoryStream]::new([byte[]]$download.Content), 'Read')
        try {
            $names = @($archive.Entries.FullName)
            if ('analysis_grid_4326.geojson' -notin $names -or !($names -match '^map(09|10|11).*\.png$')) {
                throw 'Spatial ZIP is missing its map or grid layer.'
            }
        } finally { $archive.Dispose() }
    }
    $state = Get-Content -LiteralPath (Get-DevStatePath $root $instance) -Raw | ConvertFrom-Json
    Stop-RecordedDevProcess ($state.processes | Where-Object name -eq 'analysis')
    Assert-DevPortFree $analysis
    Assert-Equal (Invoke-RestMethod "$base/api/health" -TimeoutSec 5).status 'ok' 'Business API with spatial service down'
    Stop-RecordedDevProcess ($state.processes | Where-Object name -eq 'backend')
    Assert-DevPortFree $api
    Assert-Equal (Invoke-WebRequest $base -TimeoutSec 5).StatusCode 200 'WebGIS with both APIs down'
} finally {
    & (Join-Path $root 'Stop-Dev.ps1') -Instance $instance
    $env:WPGIS_REAL_DATA_DIR = $previous
    $env:WPGIS_TEST_DATA_DIR = $previousSynthetic
}
foreach ($port in $api,$web,$analysis) { Assert-DevPortFree $port }
Write-Output 'M4 integration smoke checks passed.'

