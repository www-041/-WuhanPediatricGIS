param(
    [int]$Port = 5174,
    [int]$ApiPort = 8001,
    [int]$AnalysisPort = 8766
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$FrontendRoot = Join-Path $ProjectRoot "frontend"
$NodeModules = Join-Path $FrontendRoot "node_modules"
if (-not (Test-Path -LiteralPath $NodeModules)) {
    throw "前端依赖尚未安装。请运行: Set-Location frontend; npm --cache ..\.npm-cache install"
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "未找到 Node.js；请安装 Node.js 20.19+ 或 22.12+，然后重新打开 PowerShell。" }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "未找到 npm。" }
$env:VITE_PORT = [string]$Port
$env:WPGIS_API_PORT = [string]$ApiPort
$env:WPGIS_ANALYSIS_PORT = [string]$AnalysisPort
Set-Location -LiteralPath $FrontendRoot
& npm run dev
