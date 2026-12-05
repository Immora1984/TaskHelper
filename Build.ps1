param(
    [string]$Python = ".venv\Scripts\python.exe",
    [string]$Version
)

$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (!$Version) { $Version = (Get-Content -LiteralPath VERSION -Raw).Trim() }
    if ($Version -notmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$') {
        throw "Specify the release version as MAJOR.MINOR.PATCH."
    }
    $translation = & $Python -c "from pathlib import Path; from PySide6.QtCore import QLibraryInfo; print(Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) / 'qtbase_ru.qm')"
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $translation -PathType Leaf)) {
        throw "The Qt Russian translation was not found."
    }

    $assembly = Join-Path $PSScriptRoot "build\release\TaskHelper"
    $icon = Join-Path $PSScriptRoot "taskhelper.ico"
    $tutorialImages = Join-Path $PSScriptRoot "assets\tutorial"
    $common = @("--noconfirm", "--clean", "--windowed", "--workpath", "build\pyinstaller",
        "--specpath", "build", "--distpath", $assembly, "--icon", $icon)
    & $Python -m PyInstaller @common --onedir --name app --add-data "$icon;." --add-data "$translation;PySide6/translations" --add-data "$tutorialImages;assets/tutorial" (Join-Path $PSScriptRoot "taskhelper.pyw")
    if ($LASTEXITCODE -ne 0) { throw "TaskHelper build failed." }
    Rename-Item -LiteralPath (Join-Path $assembly "app\app.exe") -NewName "TaskHelperApp.exe"
    Set-Content -LiteralPath (Join-Path $assembly "app\version.txt") -Value $Version -Encoding ascii
    New-Item -ItemType File -Force -Path (Join-Path $assembly "app\startup-ready-v1") | Out-Null

    & $Python -m PyInstaller @common --onefile --name TaskHelper (Join-Path $PSScriptRoot "launcher.pyw")
    if ($LASTEXITCODE -ne 0) { throw "TaskHelper launcher build failed." }
    Copy-Item -LiteralPath (Join-Path $assembly "TaskHelper.exe") -Destination (Join-Path $assembly "app\TaskHelperLauncher.exe")

    New-Item -ItemType Directory -Force -Path "dist" | Out-Null
    Compress-Archive -LiteralPath $assembly -DestinationPath "dist\TaskHelper-Windows-x64.zip" -Force
}
finally {
    Pop-Location
}
