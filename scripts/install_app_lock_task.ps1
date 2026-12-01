<#
.SYNOPSIS
    Start Face Detection App Lock automatically when you sign in, as administrator.

.DESCRIPTION
    Registers a Task Scheduler task that runs "pythonw app.py --watch":
      - at log on of the current user (15 s delay so the taskbar is ready)
      - with highest privileges (needed to lock apps that run as admin)
      - in your interactive session (needed for the camera, popup and tray icon)
      - no time limit, restarts if it crashes, never two copies at once

    Run it from PowerShell opened with "Run as administrator":
        powershell -ExecutionPolicy Bypass -File scripts\install_app_lock_task.ps1
        powershell -ExecutionPolicy Bypass -File scripts\install_app_lock_task.ps1 -StartNow
    Remove the task:
        powershell -ExecutionPolicy Bypass -File scripts\install_app_lock_task.ps1 -Uninstall

.PARAMETER Python
    Full path to pythonw.exe. Detected automatically if omitted.
#>
param(
    [string]$Python,
    [switch]$StartNow,
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
$TaskName = "Face Detection App Lock"

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Please run this from PowerShell opened with 'Run as administrator'."
}

if ($Uninstall) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed the '$TaskName' task." -ForegroundColor Green
    return
}

$ProjectDir = Split-Path -Parent $PSScriptRoot
$AppPy = Join-Path $ProjectDir "app.py"
if (-not (Test-Path $AppPy)) { throw "app.py not found in $ProjectDir" }

if (-not $Python) {
    # Ask Python for its real location (avoids Store/launcher aliases), then use pythonw.exe
    $exe = (& python -c "import sys; print(sys.executable)").Trim()
    $Python = Join-Path (Split-Path $exe) "pythonw.exe"
}
if (-not (Test-Path $Python)) { throw "pythonw.exe not found at '$Python'. Pass it with -Python." }

# Make sure the packages are importable by that interpreter
& (Join-Path (Split-Path $Python) "python.exe") -c "import cv2, numpy, PySide6, psutil"
if ($LASTEXITCODE -ne 0) { throw "Missing packages. Run: pip install -r requirements.txt" }

$user = $me.Name
$action = New-ScheduledTaskAction -Execute $Python -Argument "`"$AppPy`" --watch" -WorkingDirectory $ProjectDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$trigger.Delay = "PT15S"
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force `
    -Description "Locks chosen apps until your face is verified (Face Detection App Lock)." | Out-Null

Write-Host "Registered '$TaskName'." -ForegroundColor Green
Write-Host "  Runs:    $Python `"$AppPy`" --watch"
Write-Host "  As:      $user (highest privileges, at log on)"
Write-Host "  Config:  $ProjectDir\data\watcher.toml"
Write-Host "  Log:     $ProjectDir\data\watcher.log"

if ($StartNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "Started. Look for the App Lock icon in the tray." -ForegroundColor Green
}
