# setup_windows.ps1 - one-time setup on a Windows machine. Safe to run again.
#
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1              daily update + desktop icon
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -At 11:30am  a different time
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -NoDaily     desktop icon only
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -Remove      undo both
#
# Only ONE machine should run the daily update: each run spends Odds API credits.
# The update runs while you're logged in (a locked screen is fine). If the PC was off at
# the set time, it runs the next time you log in.
param([string]$At = "10:00am", [switch]$NoDaily, [switch]$Remove)
$ErrorActionPreference = "Stop"

$task = "NBA Lab daily update"
$python = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"   # pythonw = no black window
$link = Join-Path ([Environment]::GetFolderPath("Desktop")) "NBA Lab.lnk"

if ($Remove) {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
    }
    if (Test-Path $link) { Remove-Item $link }
    Write-Output "Removed the daily update and the desktop icon."
    exit
}
if (-not (Test-Path $python)) { throw "No .venv found. Make it first: see 'Setup' in README.md" }

if (-not $NoDaily) {
    $action = New-ScheduledTaskAction -Execute $python -Argument "daily.py" -WorkingDirectory $PSScriptRoot
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings `
        -Description "Pulls last night's games and saves today's picks. Logs: data\logs" -Force | Out-Null
    Write-Output "Daily update set for $At. Logs go to data\logs."
}

if (Test-Path (Join-Path $PSScriptRoot "desktop.py")) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $s.TargetPath = $python
    $s.Arguments = "desktop.py"
    $s.WorkingDirectory = $PSScriptRoot
    $s.IconLocation = Join-Path $PSScriptRoot "assets\icon.ico"
    $s.Description = "NBA Lab"
    $s.Save()
    Write-Output "Desktop icon added: NBA Lab"
}
