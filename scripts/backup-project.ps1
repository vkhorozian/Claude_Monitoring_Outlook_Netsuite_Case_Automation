# Timed snapshot backup for Outlook Service Ticket Integration.
# Copies the project into timestamped folders. Never overwrites an old snapshot.
# Press Ctrl+C to stop the loop.

[CmdletBinding()]
param(
    [string]$BackupRoot = "C:\_MY_CODE\Cursor\Outlook Service Ticket Integration Backup Folder",
    [int]$IntervalMinutes = 20,
    [switch]$Once
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ExcludeDirNames = @(".venv", "__pycache__", ".pytest_cache", "logs", "_recovery")
$ExcludeNamePatterns = @("*.db", "*.db-journal", "*.db-shm", "*.db-wal", "_BACKUP_CHANGES.txt")
$SnapshotNamePattern = "^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$"

function Write-BackupLog {
    param([string]$Message)
    $logFile = Join-Path $BackupRoot "backup.log"
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
    Write-Host $line
}

function Test-ExcludedRelativePath {
    param([string]$RelativePath)
    $parts = $RelativePath -split "[\\/]"
    foreach ($part in $parts) {
        if ($ExcludeDirNames -contains $part) {
            return $true
        }
    }
    $leaf = $parts[-1]
    foreach ($pattern in $ExcludeNamePatterns) {
        if ($leaf -like $pattern) {
            return $true
        }
    }
    return $false
}

function Get-FileInventory {
    param([string]$Root)

    $map = @{}
    if (-not (Test-Path -LiteralPath $Root)) {
        return ,$map
    }

    $rootFull = (Resolve-Path -LiteralPath $Root).Path.TrimEnd("\")
    $pending = New-Object System.Collections.Generic.Queue[string]
    $pending.Enqueue($rootFull)

    while ($pending.Count -gt 0) {
        $dir = $pending.Dequeue()
        Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_.PSIsContainer) {
                if ($ExcludeDirNames -contains $_.Name) {
                    return
                }
                if ((Test-Path -LiteralPath $BackupRoot) -and
                    ($_.FullName.TrimEnd("\") -eq (Resolve-Path -LiteralPath $BackupRoot).Path.TrimEnd("\"))) {
                    return
                }
                $pending.Enqueue($_.FullName)
                return
            }

            $relative = $_.FullName.Substring($rootFull.Length).TrimStart("\", "/")
            $relative = $relative -replace "/", "\"
            if (Test-ExcludedRelativePath -RelativePath $relative) {
                return
            }

            $file = $_
            try {
                $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
                $map[$relative] = $hash
            }
            catch {
                $fallback = "{0}|{1}" -f $file.Length, $file.LastWriteTimeUtc.Ticks
                $map[$relative] = $fallback
            }
        }
    }
    # Unary comma preserves an empty hashtable (PowerShell unwraps @{} to $null otherwise).
    return ,$map
}

function Get-LatestSnapshotDir {
    if (-not (Test-Path -LiteralPath $BackupRoot)) {
        return $null
    }
    $dirs = Get-ChildItem -LiteralPath $BackupRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match $SnapshotNamePattern } |
        Sort-Object Name -Descending
    if ($dirs) {
        return $dirs[0].FullName
    }
    return $null
}

function Compare-Inventories {
    param(
        [hashtable]$Previous,
        [hashtable]$Current
    )

    if ($null -eq $Previous) { $Previous = @{} }
    if ($null -eq $Current) { $Current = @{} }

    $added = New-Object System.Collections.Generic.List[string]
    $modified = New-Object System.Collections.Generic.List[string]
    $deleted = New-Object System.Collections.Generic.List[string]

    foreach ($key in $Current.Keys) {
        if (-not $Previous.ContainsKey($key)) {
            $added.Add($key) | Out-Null
        }
        elseif ($Previous[$key] -ne $Current[$key]) {
            $modified.Add($key) | Out-Null
        }
    }
    foreach ($key in $Previous.Keys) {
        if (-not $Current.ContainsKey($key)) {
            $deleted.Add($key) | Out-Null
        }
    }

    return [pscustomobject]@{
        Added    = @($added | Sort-Object)
        Modified = @($modified | Sort-Object)
        Deleted  = @($deleted | Sort-Object)
        HasChanges = ($added.Count -gt 0 -or $modified.Count -gt 0 -or $deleted.Count -gt 0)
    }
}

function Write-ChangesFile {
    param(
        [string]$Path,
        [string]$SnapshotName,
        [string]$PreviousName,
        [pscustomobject]$Diff
    )

    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add("Snapshot: $SnapshotName") | Out-Null
    if ($PreviousName) {
        $lines.Add("Compared to: $PreviousName") | Out-Null
    }
    else {
        $lines.Add("Compared to: (first snapshot)") | Out-Null
    }
    $lines.Add("") | Out-Null

    if (-not $PreviousName) {
        $lines.Add("First snapshot of the project. No previous version to compare.") | Out-Null
        $lines.Add(("File count: {0}" -f $Diff.Added.Count)) | Out-Null
    }
    else {
        $lines.Add("Modified:") | Out-Null
        if ($Diff.Modified.Count -eq 0) {
            $lines.Add("  (none)") | Out-Null
        }
        else {
            foreach ($item in $Diff.Modified) {
                $lines.Add("  $item") | Out-Null
            }
        }
        $lines.Add("") | Out-Null
        $lines.Add("Added:") | Out-Null
        if ($Diff.Added.Count -eq 0) {
            $lines.Add("  (none)") | Out-Null
        }
        else {
            foreach ($item in $Diff.Added) {
                $lines.Add("  $item") | Out-Null
            }
        }
        $lines.Add("") | Out-Null
        $lines.Add("Deleted:") | Out-Null
        if ($Diff.Deleted.Count -eq 0) {
            $lines.Add("  (none)") | Out-Null
        }
        else {
            foreach ($item in $Diff.Deleted) {
                $lines.Add("  $item") | Out-Null
            }
        }
    }

    Set-Content -LiteralPath $Path -Value $lines -Encoding UTF8
}

function Invoke-ProjectSnapshot {
    if (-not (Test-Path -LiteralPath $ProjectRoot)) {
        throw "Project folder not found: $ProjectRoot"
    }

    New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null

    $snapshotName = Get-Date -Format "yyyy-MM-dd_HH-mm-ss"
    $dest = Join-Path $BackupRoot $snapshotName
    if (Test-Path -LiteralPath $dest) {
        $snapshotName = "{0}_{1}" -f $snapshotName, (Get-Random -Maximum 99)
        $dest = Join-Path $BackupRoot $snapshotName
    }

    Write-Host "Scanning project files..."
    $current = Get-FileInventory -Root $ProjectRoot
    $previousDir = Get-LatestSnapshotDir
    $previousName = $null
    $previous = @{}
    if ($previousDir) {
        $previousName = Split-Path -Leaf $previousDir
        $previous = Get-FileInventory -Root $previousDir
    }

    $diff = Compare-Inventories -Previous $previous -Current $current
    if ($previousDir -and -not $diff.HasChanges) {
        Write-BackupLog "No changes since $previousName. Snapshot skipped."
        return
    }

    Write-Host "Copying to $dest"
    $xdArgs = @("/XD") + $ExcludeDirNames
    $xfArgs = @("/XF", "*.db", "*.db-journal", "*.db-shm", "*.db-wal")
    $robocopyArgs = @(
        $ProjectRoot,
        $dest,
        "/E",
        "/R:2",
        "/W:1",
        "/NFL",
        "/NDL",
        "/NJH",
        "/NJS",
        "/NP"
    ) + $xdArgs + $xfArgs

    & robocopy @robocopyArgs | Out-Null
    $rc = $LASTEXITCODE
    # Robocopy: 0-7 means copy finished with extra/mismatched files; 8+ is failure.
    if ($rc -ge 8) {
        Write-BackupLog "ERROR robocopy exit $rc while copying to $snapshotName"
        throw "robocopy failed with exit code $rc"
    }

    $changesPath = Join-Path $dest "_BACKUP_CHANGES.txt"
    Write-ChangesFile -Path $changesPath -SnapshotName $snapshotName -PreviousName $previousName -Diff $diff

    $changeCount = $diff.Added.Count + $diff.Modified.Count + $diff.Deleted.Count
    if ($previousName) {
        Write-BackupLog "Saved $snapshotName ($changeCount file change(s) vs $previousName)."
    }
    else {
        Write-BackupLog "Saved $snapshotName (first snapshot, $($diff.Added.Count) files)."
    }
}

Write-Host "Project:  $ProjectRoot"
Write-Host "Backups:  $BackupRoot"
Write-Host "Interval: $IntervalMinutes minute(s)"
Write-Host "Press Ctrl+C to stop."
Write-Host ""

New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
Write-BackupLog "Backup loop started. Interval ${IntervalMinutes}m."

try {
    while ($true) {
        try {
            Invoke-ProjectSnapshot
        }
        catch {
            Write-BackupLog ("ERROR {0}" -f $_.Exception.Message)
        }

        if ($Once) {
            break
        }

        $next = (Get-Date).AddMinutes($IntervalMinutes).ToString("HH:mm:ss")
        Write-Host "Next backup at $next. Press Ctrl+C to stop."
        Start-Sleep -Seconds ($IntervalMinutes * 60)
    }
}
finally {
    Write-BackupLog "Backup loop stopped."
}
