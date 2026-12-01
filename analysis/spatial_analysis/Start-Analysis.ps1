param([int]$Port = 8766, [string]$PythonExe = '', [string]$DependencyPath = '')
$ErrorActionPreference = 'Stop'
if (-not $PythonExe) {
    $localRuntimeFile = Join-Path $PSScriptRoot '.local-runtime.json'
    if (Test-Path -LiteralPath $localRuntimeFile) {
        $localRuntime = Get-Content -LiteralPath $localRuntimeFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $PythonExe = $localRuntime.python
        if (-not $DependencyPath) { $DependencyPath = $localRuntime.dependencies }
    } else {
        $repoPython = Join-Path $PSScriptRoot '../../.venv/Scripts/python.exe'
        if (Test-Path -LiteralPath $repoPython) { $PythonExe = $repoPython }
        else { $PythonExe = (Get-Command python -ErrorAction Stop).Source }
    }
}
$priorPath = $env:PYTHONPATH
$priorEncoding = $env:PYTHONIOENCODING
try {
    if ($DependencyPath) { $env:PYTHONPATH = $DependencyPath + [IO.Path]::PathSeparator + $priorPath }
    $env:PYTHONIOENCODING = 'utf-8'
    & $PythonExe -B (Join-Path $PSScriptRoot 'scripts/workbench.py') --port $Port
    if ($LASTEXITCODE -ne 0) { throw '分析界面启动失败，请检查 Python 与 requirements.txt 中的依赖。' }
} finally { $env:PYTHONPATH = $priorPath; $env:PYTHONIOENCODING = $priorEncoding }
