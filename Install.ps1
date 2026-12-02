param([string]$Python = "python")

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$environment = Join-Path $root ".venv"
$interpreter = Join-Path $environment "Scripts\python.exe"
$launcher = Join-Path $environment "Scripts\pythonw.exe"

if (!(Test-Path -LiteralPath $interpreter -PathType Leaf)) {
    & $Python -m venv $environment
    if ($LASTEXITCODE -ne 0) { throw "Python 3.10+ is required to create the virtual environment." }
}

& $interpreter -m pip --disable-pip-version-check install -r (Join-Path $root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

$desktop = [Environment]::GetFolderPath("DesktopDirectory")
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $desktop "TaskHelper.lnk"))
$shortcut.TargetPath = $launcher
$shortcut.Arguments = '"' + (Join-Path $root "taskhelper.pyw") + '"'
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = (Join-Path $root "taskhelper.ico") + ",0"
$shortcut.Description = "TaskHelper"
$shortcut.Save()
Write-Host "TaskHelper shortcut created on the desktop."
