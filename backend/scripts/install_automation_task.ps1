# Register a per-user worker at Windows logon. Run from PowerShell as the workspace user.
$ErrorActionPreference = "Stop"
$backend = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $backend ".venv\Scripts\pythonw.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Create the backend virtual environment first." }
$log = Join-Path $backend "automation-worker.log"
$action = New-ScheduledTaskAction -Execute $python -Argument ('-m app.automation_worker --log-file "' + $log + '"') -WorkingDirectory $backend
$trigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Consistency OS Automation Worker" -Action $action -Trigger $trigger -Settings $settings -Description "Runs Consistency OS scheduled automations." -Force
Start-ScheduledTask -TaskName "Consistency OS Automation Worker"
