# setup_windows.ps1 - one-time setup on a Windows machine. Safe to run again.
#
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1              daily update + desktop icon
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -At 11:30am  a different time
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -NoDaily     desktop icon only
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -Phone       iPhone access (needs Tailscale; run as administrator)
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1 -Remove      undo all of it
#
# Only ONE machine should run the daily update: each run spends Odds API credits.
# The update runs while you're logged in (a locked screen is fine). If the PC was off at
# the set time, it runs the next time you log in.
param([string]$At = "10:00am", [switch]$NoDaily, [switch]$Phone, [switch]$Remove)
$ErrorActionPreference = "Stop"

$task = "NBA Lab daily update"
$phoneTask = "NBA Lab for phone"
$python = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"   # pythonw = no black window
$link = Join-Path ([Environment]::GetFolderPath("Desktop")) "NBA Lab.lnk"

if ($Remove) {
    foreach ($name in $task, $phoneTask) {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            Stop-ScheduledTask -TaskName $name
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
        }
    }
    if (Test-Path $link) { Remove-Item $link }
    Write-Output "Removed the daily update, phone access and the desktop icon. (To also unlink Tailscale: tailscale serve reset)"
    exit
}
if (-not (Test-Path $python)) { throw "No .venv found. Make it first: see 'Setup' in README.md" }

if ($Phone) {   # only this part, so it never touches the daily update
    & (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") (Join-Path $PSScriptRoot "phone.py") link
    if ($LASTEXITCODE) { exit 1 }
    $action = New-ScheduledTaskAction -Execute $python -Argument "phone.py" -WorkingDirectory $PSScriptRoot
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    # TimeLimit zero = never stop it (the default is 3 days)
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
    Stop-ScheduledTask -TaskName $phoneTask -ErrorAction SilentlyContinue
    Register-ScheduledTask -TaskName $phoneTask -Action $action -Trigger $trigger -Settings $settings `
        -Description "Keeps NBA Lab running for your phone. Log: data\logs\phone.log" -Force | Out-Null
    Start-ScheduledTask -TaskName $phoneTask
    Write-Output "Phone access is on, and starts by itself when you log in."
    exit
}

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
