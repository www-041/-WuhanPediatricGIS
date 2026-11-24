param(
    [int]$ApiPort = 8001,
    [int]$WebPort = 5174
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$FrontendRoot = Join-Path $ProjectRoot "frontend"
$ViteEntry = Join-Path $FrontendRoot "node_modules\vite\bin\vite.js"
$NodeCommand = Get-Command node -ErrorAction SilentlyContinue
$StateFile = Join-Path $ProjectRoot "outputs\dev\processes.json"

if (-not (Test-Path -LiteralPath $PythonExe)) { throw "项目虚拟环境不存在；请先安装项目 Python 依赖。" }
if (-not (Test-Path -LiteralPath $ViteEntry)) { throw "前端依赖尚未安装；请运行 npm --cache ..\.npm-cache install（在 frontend 目录中）。" }
if (-not $NodeCommand) { throw "未找到 Node.js。" }
if (Test-Path -LiteralPath $StateFile) {
    $existingState = Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json
    $running = @($existingState.processes | Where-Object { Get-Process -Id $_.pid -ErrorAction SilentlyContinue })
    if ($running.Count -gt 0) { throw "开发服务似乎已启动；先运行 .\Stop-Dev.ps1，或使用其他端口。" }
    Remove-Item -LiteralPath $StateFile -Force
}

$logRoot = Join-Path $ProjectRoot "outputs\dev"
$runName = Get-Date -Format "yyyyMMdd_HHmmss"
$runDirectory = Join-Path $logRoot $runName
New-Item -ItemType Directory -Path $runDirectory -Force | Out-Null
$backendOut = Join-Path $runDirectory "backend.log"
$backendErr = Join-Path $runDirectory "backend.error.log"
$frontendOut = Join-Path $runDirectory "frontend.log"
$frontendErr = Join-Path $runDirectory "frontend.error.log"

$env:WPGIS_PROJECT_ROOT = $ProjectRoot
$env:WPGIS_TEST_DATA_DIR = Join-Path $ProjectRoot "data\test"
$env:WPGIS_REAL_DATA_DIR = Join-Path $ProjectRoot "data\processed\accepted_v1"
$env:WPGIS_API_PORT = [string]$ApiPort
$env:VITE_PORT = [string]$WebPort

$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath $PythonExe -ArgumentList @("-m", "uvicorn", "backend.wpgis_api.main:app", "--host", "127.0.0.1", "--port", [string]$ApiPort) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr -PassThru
    $frontendProcess = Start-Process -FilePath $NodeCommand.Source -ArgumentList @($ViteEntry, "--host", "127.0.0.1", "--port", [string]$WebPort, "--strictPort") -WorkingDirectory $FrontendRoot -WindowStyle Hidden -RedirectStandardOutput $frontendOut -RedirectStandardError $frontendErr -PassThru
    $state = [ordered]@{
        started_at = (Get-Date).ToString("o")
        api_port = $ApiPort
        web_port = $WebPort
        log_directory = $runDirectory
        processes = @(
            @{ name = "backend"; pid = $backendProcess.Id; start_time = $backendProcess.StartTime.ToString("o") },
            @{ name = "frontend"; pid = $frontendProcess.Id; start_time = $frontendProcess.StartTime.ToString("o") }
        )
    }
    $state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $StateFile -Encoding utf8

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ($backendProcess.HasExited -or $frontendProcess.HasExited) { break }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$ApiPort/api/health" -TimeoutSec 2
            $web = Invoke-WebRequest -Uri "http://127.0.0.1:$WebPort/" -TimeoutSec 2
            if ($health.status -eq "ok" -and $web.StatusCode -eq 200) { $ready = $true; break }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ready) {
        Get-Content -LiteralPath $backendErr,$frontendErr -ErrorAction SilentlyContinue | Write-Output
        throw "开发服务未能在预期端口启动；检查日志目录 $runDirectory。"
    }
    Write-Output "Backend: http://127.0.0.1:$ApiPort (API docs: /docs)"
    Write-Output "Frontend: http://127.0.0.1:$WebPort"
    Write-Output "Logs: $runDirectory"
    Write-Output "Stop services: .\Stop-Dev.ps1"
} catch {
    foreach ($serviceProcess in @($frontendProcess, $backendProcess)) {
        if ($serviceProcess -and -not $serviceProcess.HasExited) { Stop-Process -Id $serviceProcess.Id -Force -ErrorAction SilentlyContinue }
    }
    Remove-Item -LiteralPath $StateFile -Force -ErrorAction SilentlyContinue
    throw
}
