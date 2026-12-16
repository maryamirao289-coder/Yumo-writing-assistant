$ErrorActionPreference = 'Stop'

$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$command = Get-Command pyinstaller.exe -ErrorAction SilentlyContinue
if ($command) {
    $pyInstaller = $command.Source
}
else {
    $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\Scripts\pyinstaller.exe'
    if (-not (Test-Path -LiteralPath $candidate)) {
        throw '未找到 PyInstaller。请安装 Python 3.11 与 PyInstaller 后重试。'
    }
    $pyInstaller = $candidate
}

Push-Location $project
try {
    & $pyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name '羽墨' `
        --icon (Join-Path $project 'icon.ico') `
        --add-data ((Join-Path $project 'icon.png') + ';.') `
        --version-file (Join-Path $project 'version_info.txt') `
        --distpath 'release' `
        --workpath 'build\pyinstaller' `
        --specpath 'build' `
        'main.py'

    $built = Join-Path $project 'release\羽墨.exe'
    $final = Join-Path $project 'release\羽墨-写作助手-1.3.0.exe'
    if (-not (Test-Path -LiteralPath $built)) {
        throw '打包结束，但没有找到生成的 EXE。'
    }
    Move-Item -LiteralPath $built -Destination $final -Force
    Write-Output "BUILD_OK=$final"
}
finally {
    Pop-Location
}
