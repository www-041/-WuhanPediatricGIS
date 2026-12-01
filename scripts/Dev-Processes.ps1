function Get-DevStatePath([string]$Root, [string]$Instance) {
    $name = if ($Instance -eq 'default') { 'processes.json' } else { "processes-$Instance.json" }
    Join-Path $Root "outputs/dev/$name"
}

function Get-RecordedDevProcess($Record) {
    $process = Get-Process -Id $Record.pid -ErrorAction SilentlyContinue
    if ($process) {
        $recorded = if ($Record.start_time -is [DateTime]) { $Record.start_time.ToUniversalTime() } else { [DateTimeOffset]::Parse([string]$Record.start_time).UtcDateTime }
        $difference = ($process.StartTime.ToUniversalTime() - $recorded).Duration()
        if ($difference.TotalMilliseconds -lt 2) { $process }
    }
}

function Stop-RecordedDevProcess($Record) {
    $process = Get-RecordedDevProcess $Record
    if ($process) {
        # Windows venv Python can delegate to a child process. Stop the owned tree.
        & taskkill.exe /PID $process.Id /T /F | Out-Null
        if ($LASTEXITCODE -and (Get-RecordedDevProcess $Record)) {
            throw "Could not stop managed service $($Record.name), PID $($Record.pid)."
        }
    }
}

function Assert-DevPortFree([int]$Port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    $listener.ExclusiveAddressUse = $true
    try { $listener.Start() }
    catch { throw "Local port $Port is in use. Select another port." }
    finally { $listener.Stop() }
}
