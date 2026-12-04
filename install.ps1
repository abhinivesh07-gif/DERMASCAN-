<#
.SYNOPSIS
    One-Line Universal Windows Installer for DermaScan AI.
    Usage:
      irm https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/install.ps1 | iex
#>
$ErrorActionPreference = 'Stop'

$Repo = if ($env:DERMASCAN_GITHUB_REPO) { $env:DERMASCAN_GITHUB_REPO } else { 'abhinivesh07-gif/DERMASCAN-' }
$InstallDir = Join-Path $env:LOCALAPPDATA 'DermaScan-AI'
$ZipUrl = "https://github.com/$Repo/archive/refs/heads/main.zip"
$TmpZip = Join-Path $env:TEMP 'dermascan_main.zip'

Write-Host '============================================================' -ForegroundColor Cyan
Write-Host '  DermaScan AI — 1-Click Offline App Installer for Windows  ' -ForegroundColor Cyan
Write-Host '============================================================' -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host '[ERROR] Python 3.10+ not found. Installing via winget or please install from python.org...' -ForegroundColor Red
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [System.Environment]::GetEnvironmentVariable('Path', 'User')
    } else {
        throw 'Please install Python 3.10+ from https://www.python.org/downloads/ and re-run.'
    }
}

Write-Host "[1/4] Downloading DermaScan AI from github.com/$Repo ..." -ForegroundColor Yellow
Invoke-WebRequest -Uri $ZipUrl -OutFile $TmpZip -UseBasicParsing

$ExtractTmp = Join-Path $env:TEMP 'dermascan_extract'
if (Test-Path $ExtractTmp) { Remove-Item -Recurse -Force $ExtractTmp }
Expand-Archive -Path $TmpZip -DestinationPath $ExtractTmp -Force
$ExtractedRoot = (Get-ChildItem $ExtractTmp -Directory | Select-Object -First 1).FullName

if (-not (Test-Path $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}
Copy-Item -Path (Join-Path $ExtractedRoot '*') -Destination $InstallDir -Recurse -Force
Remove-Item -Force $TmpZip -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $ExtractTmp -ErrorAction SilentlyContinue

Set-Location $InstallDir
Write-Host "[2/4] Setting up isolated Python environment in $InstallDir\.venv ..." -ForegroundColor Yellow
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    python -m venv .venv
}
& '.\.venv\Scripts\python.exe' -m pip install --upgrade pip -q
& '.\.venv\Scripts\python.exe' -m pip install -r backend\requirements.txt

Write-Host '[3/4] Downloading Offline INT8 Personal AI Bot (1.47 GB)...' -ForegroundColor Yellow
$env:DERMASCAN_GITHUB_REPO = $Repo
& '.\.venv\Scripts\python.exe' backend\ml\download_personal_bot.py

Write-Host '[4/4] Creating Desktop & Start Menu shortcuts...' -ForegroundColor Yellow
$ws = New-Object -ComObject WScript.Shell
$target = Join-Path $InstallDir 'Launch_DermaScan_AI.bat'
$icon = Join-Path $InstallDir 'frontend\public\dermascan.ico'
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
    $sc = $ws.CreateShortcut((Join-Path $dir 'DermaScan AI.lnk'))
    $sc.TargetPath = $target
    $sc.WorkingDirectory = $InstallDir
    if (Test-Path $icon) { $sc.IconLocation = $icon }
    $sc.Description = 'DermaScan AI — Offline 14-Language Skin Condition Recognition App'
    $sc.Save()
}

Write-Host ''
Write-Host 'DermaScan AI is installed! Launching app window...' -ForegroundColor Green
Start-Process -FilePath $target -WorkingDirectory $InstallDir
