# EHS Inspector Agent v0.5.1: stop only this installation's Python backend.
# Windows PowerShell 5.1 compatible. No global taskkill, no change to startup.
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
$venvPython = [IO.Path]::GetFullPath((Join-Path $root '.venv\Scripts\python.exe'))
$port = 8765

function Get-EhsLaunchers {
    $all = @(Get-CimInstance Win32_Process)
    $launchers = @($all | Where-Object {
        ($_.Name -ieq 'python.exe' -or $_.Name -ieq 'pythonw.exe') -and
        -not [string]::IsNullOrEmpty($_.ExecutablePath) -and
        [string]::Equals($_.ExecutablePath, $venvPython, [StringComparison]::OrdinalIgnoreCase) -and
        $_.CommandLine -match '(?i)(?:^|[\s/"\\])run_demo\.py(?=[\s"]|$)'
    })
    return @{ all = $all; launchers = $launchers }
}
try {
    $snapshot = Get-EhsLaunchers
    $launchers = @($snapshot.launchers)
    $all = @($snapshot.all)
    if ($launchers.Count -eq 0) {
        $listener = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
        if ($listener.Count -gt 0) {
            Write-Host "No matching EHS v0.5.1 process found. Port $port is owned by an unverified process; not touching it."
            exit 2
        }
        Write-Host "EHS Inspector Agent v0.5.1 is already stopped; port $port is free."
        exit 0
    }

    # Collect Python descendants of the uniquely identified local venv launcher.
    # Do not kill browsers, Node/RDC, PowerShell, other apps or unrelated Python.
    $seen = @{}
    $queue = New-Object 'System.Collections.Generic.Queue[object]'
    $targets = New-Object 'System.Collections.Generic.List[object]'
    foreach ($item in $launchers) {
        $seen[[int]$item.ProcessId] = $true
        $queue.Enqueue($item)
        $targets.Add($item)
    }
    while ($queue.Count -gt 0) {
        $parent = $queue.Dequeue()
        foreach ($candidate in $all) {
            $pidValue = [int]$candidate.ProcessId
            if ($seen.ContainsKey($pidValue)) { continue }
            if ([int]$candidate.ParentProcessId -ne [int]$parent.ProcessId) { continue }
            if ($candidate.Name -ine 'python.exe' -and $candidate.Name -ine 'pythonw.exe') { continue }
            if ($candidate.CreationDate -lt $parent.CreationDate) { continue }
            $seen[$pidValue] = $true
            $queue.Enqueue($candidate)
            $targets.Add($candidate)
        }
    }

    # Children first, then the verified venv launcher.
    $stopped = New-Object 'System.Collections.Generic.List[int]'
    [array]$ordered = @($targets | Select-Object -ExpandProperty ProcessId)
    [array]::Reverse($ordered)
    foreach ($id in $ordered) {
        $original = @($targets | Where-Object { [int]$_.ProcessId -eq [int]$id })[0]
        $live = Get-CimInstance Win32_Process -Filter ("ProcessId = " + [int]$id) -ErrorAction SilentlyContinue
        if ($null -eq $live) { continue }
        if ($live.CreationDate -ne $original.CreationDate) {
            Write-Host ("PID reuse detected for {0}; refusing to stop it." -f $id)
            continue
        }
        try {
            Stop-Process -Id ([int]$id) -Force -ErrorAction Stop
            $stopped.Add([int]$id)
        } catch {
            $still = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
            if ($null -ne $still) {
                Write-Host ("Failed to stop EHS process {0}: {1}" -f $id, $_.Exception.Message)
            }
        }
    }

    Start-Sleep -Milliseconds 500
    $remaining = @(Get-EhsLaunchers).launchers
    $occupied = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    Write-Host ("Stopped EHS backend processes: {0}" -f ($stopped -join ', '))
    if ($remaining.Count -eq 0 -and $occupied.Count -eq 0) {
        Write-Host "EHS backend has fully exited; http://127.0.0.1:8765/ is no longer listening."
        Write-Host "RDC, other Python processes and browser windows were left untouched."
        exit 0
    }
    if ($remaining.Count -gt 0) {
        Write-Host ("WARNING: {0} EHS launcher process(es) remain." -f $remaining.Count)
    }
    if ($occupied.Count -gt 0) {
        Write-Host ("WARNING: port {0} is still occupied, possibly by another application." -f $port)
    }
    exit 1
} catch {
    Write-Host ("Shutdown check failed: {0}" -f $_.Exception.Message)
    exit 3
}
