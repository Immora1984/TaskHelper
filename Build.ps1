param([string]$Python = ".venv\Scripts\python.exe")

$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $translation = & $Python -c "from pathlib import Path; from PySide6.QtCore import QLibraryInfo; print(Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) / 'qtbase_ru.qm')"
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $translation -PathType Leaf)) {
        throw "The Qt Russian translation was not found."
    }

    & $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name TaskHelper `
        --icon taskhelper.ico --add-data "taskhelper.ico;." `
        --add-data "$translation;PySide6/translations" taskhelper.pyw
    if ($LASTEXITCODE -ne 0) { throw "TaskHelper build failed." }

    Compress-Archive -Path "dist\TaskHelper" -DestinationPath "dist\TaskHelper-Windows-x64.zip" -Force
}
finally {
    Pop-Location
}
