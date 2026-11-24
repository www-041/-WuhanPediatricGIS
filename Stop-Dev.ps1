$ErrorActionPreference = "Stop"
$StateFile = Join-Path $PSScriptRoot "outputs\dev\processes.json"
if (-not (Test-Path -LiteralPath $StateFile)) {
    Write-Output "没有记录中的 M2 开发服务进程。"
    return
}
$state = Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json
foreach ($item in $state.processes) {
    $process = Get-Process -Id $item.pid -ErrorAction SilentlyContinue
    if ($process) {
        $sameProcess = [Math]::Abs(($process.StartTime - [DateTime]::Parse($item.start_time)).TotalSeconds) -lt 2
        if ($sameProcess) {
            Stop-Process -Id $item.pid -Force
            Write-Output "Stopped $($item.name) (PID $($item.pid))."
        }
    }
}
Remove-Item -LiteralPath $StateFile -Force
