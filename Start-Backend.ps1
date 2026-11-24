param(
    [int]$Port = 8001,
    [string]$HostAddress = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $PythonExe)) {
    throw "项目虚拟环境不存在。请先从项目目录运行: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e '.[dev]'"
}
& $PythonExe -c "import fastapi, uvicorn, wpgis"
if ($LASTEXITCODE -ne 0) { throw "后端依赖未安装。请运行 .\.venv\Scripts\python.exe -m pip install -e '.[dev]'" }
$env:WPGIS_PROJECT_ROOT = $ProjectRoot
$env:WPGIS_TEST_DATA_DIR = Join-Path $ProjectRoot "data\test"
$env:WPGIS_REAL_DATA_DIR = Join-Path $ProjectRoot "data\processed\accepted_v1"
$env:WPGIS_API_PORT = [string]$Port
Set-Location -LiteralPath $ProjectRoot
& $PythonExe -m uvicorn backend.wpgis_api.main:app --host $HostAddress --port $Port
