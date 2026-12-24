#requires -version 5
<#
    Патчер русской локализации F95Checker для Windows (без Python).

    Подкладывает локализованные модули в уже собранную официальную сборку
    (lib/library.zip или lib/modules), копирует пакет перевода и делает бэкап.

    Запуск:  powershell -NoProfile -ExecutionPolicy Bypass -File patch-ru.ps1
             powershell -NoProfile -ExecutionPolicy Bypass -File patch-ru.ps1 -Target "C:\Games\F95Checker"
             powershell -NoProfile -ExecutionPolicy Bypass -File patch-ru.ps1 -Restore
#>

param(
    [string]$Target = "",
    [switch]$Restore,
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem | Out-Null

# The script lives in <kit>/tools (or <repo>/tools); the kit root is its parent.
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $Root "modules"))) { $Root = $PSScriptRoot }
if (-not $Target) { $Target = $Root }

$Modules = @(
    "common/structs.py",
    "modules/api.py",
    "modules/callbacks.py",
    "modules/db.py",
    "modules/gui.py",
    "modules/i18n.py",
    "modules/notification_proc.py"
)
$Packages = @("modules", "common")

function Find-App {
    param([string]$Start)
    $candidates = @()
    if (Test-Path -LiteralPath $Start) { $candidates += (Resolve-Path -LiteralPath $Start).Path }
    $parent = Split-Path -Parent $Start
    if ($parent -and (Test-Path -LiteralPath $parent)) { $candidates += $parent }
    foreach ($dir in @($candidates)) {
        $children = @()
        try { $children = Get-ChildItem -LiteralPath $dir -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName } catch { }
        foreach ($candidate in @($dir) + $children) {
            $exe = Get-ChildItem -LiteralPath $candidate -Filter "F95Checker*.exe" -ErrorAction SilentlyContinue
            if ($exe -and (Test-Path -LiteralPath (Join-Path $candidate "lib"))) { return (Resolve-Path -LiteralPath $candidate).Path }
        }
    }
    return $null
}

$App = Find-App -Start $Target
if (-not $App) {
    Write-Host "Не удалось найти сборку F95Checker (F95Checker.exe рядом с папкой lib)." -ForegroundColor Red
    Write-Host "Распакуйте архив в папку с F95Checker.exe или укажите её:"
    Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File patch-ru.ps1 -Target ""C:\Games\F95Checker"""
    exit 1
}
Write-Host "Папка программы: $App"

$LibDir = Join-Path $App "lib"
$Archive = $null
foreach ($file in (Get-ChildItem -LiteralPath $LibDir -Filter "*.zip" -ErrorAction SilentlyContinue)) {
    $probe = [System.IO.Compression.ZipFile]::OpenRead($file.FullName)
    $hasModules = $false
    foreach ($entry in $probe.Entries) {
        if ($entry.FullName.StartsWith("modules/")) { $hasModules = $true; break }
    }
    $probe.Dispose()
    if ($hasModules) { $Archive = $file; break }
}
$Folder = $null
if (Test-Path -LiteralPath (Join-Path $LibDir "modules")) { $Folder = $LibDir }

if (-not $Archive -and -not $Folder) {
    Write-Host "В папке lib не найден ни library.zip с модулями, ни lib\modules." -ForegroundColor Red
    Write-Host "Похоже, это не официальная сборка cx_Freeze."
    exit 1
}

if ($Restore) {
    $done = $false
    if ($Archive) {
        $backup = "$($Archive.FullName).pre-ru"
        if (Test-Path -LiteralPath $backup) {
            Move-Item -LiteralPath $backup -Destination $Archive.FullName -Force
            Write-Host "Восстановлен $($Archive.Name)"
            $done = $true
        }
    }
    if ($Folder) {
        Get-ChildItem -LiteralPath $Folder -Recurse -Filter "*.pre-ru" -ErrorAction SilentlyContinue | ForEach-Object {
            $original = $_.FullName -replace "\.pre-ru$", ""
            Move-Item -LiteralPath $_.FullName -Destination $original -Force
            Write-Host "Восстановлен $original"
            $done = $true
        }
    }
    $languages = Join-Path $App "resources\languages"
    if (Test-Path -LiteralPath $languages) {
        Remove-Item -LiteralPath $languages -Recurse -Force
        Write-Host "Удалены resources\languages"
        $done = $true
    }
    if (-not $done) { Write-Host "Нечего восстанавливать: бэкап не найден." -ForegroundColor Yellow }
    exit 0
}

Write-Host ""
if ($Archive) { Write-Host "Модули: lib\$($Archive.Name)" }
if ($Folder) { Write-Host "Модули: lib\modules" }

if (-not $Yes) {
    $answer = Read-Host "Пропатчить эту сборку? Будет создан бэкап. [y/N]"
    if ($answer -notmatch "^(y|yes|д|да)$") { Write-Host "Отменено."; exit 1 }
}

if ($Archive) {
    $backup = "$($Archive.FullName).pre-ru"
    if (-not (Test-Path -LiteralPath $backup)) {
        Copy-Item -LiteralPath $Archive.FullName -Destination $backup -Force
        Write-Host "Бэкап: $backup"
    }
    $zip = [System.IO.Compression.ZipFile]::Open($Archive.FullName, [System.IO.Compression.ZipArchiveMode]::Update)
    try {
        foreach ($relative in $Modules) {
            $local = Join-Path $Root $relative
            if (-not (Test-Path -LiteralPath $local)) { Write-Host "  пропущен $relative (нет в архиве локализации)" -ForegroundColor Yellow; continue }
            $stem = $relative -replace "\.py$", ""
            foreach ($suffix in @(".pyc", ".pyo")) {
                $old = $zip.GetEntry("$stem$suffix")
                if ($old) { $old.Delete() }
            }
            $existing = $zip.GetEntry($relative)
            if ($existing) { $existing.Delete() }
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $local, $relative, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
            Write-Host "  добавлен $relative"
        }
        foreach ($package in $Packages) {
            $hasInit = $false
            foreach ($name in @("$package/__init__.py", "$package/__init__.pyc")) {
                if ($zip.GetEntry($name)) { $hasInit = $true }
            }
            if (-not $hasInit) {
                $entry = $zip.CreateEntry("$package/__init__.py")
                $writer = New-Object System.IO.StreamWriter($entry.Open())
                $writer.WriteLine("# namespace package, created by the F95Checker russian patch")
                $writer.Dispose()
                Write-Host "  добавлен $package/__init__.py"
            }
        }
    } finally {
        $zip.Dispose()
    }
}

if ($Folder) {
    foreach ($relative in $Modules) {
        $local = Join-Path $Root $relative
        if (-not (Test-Path -LiteralPath $local)) { continue }
        $destination = Join-Path $Folder $relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
        foreach ($suffix in @(".pyc", ".pyo")) {
            $stale = ($destination -replace "\.py$", "") + $suffix
            if (Test-Path -LiteralPath $stale) { Move-Item -LiteralPath $stale -Destination "$stale.pre-ru" -Force }
        }
        Copy-Item -LiteralPath $local -Destination $destination -Force
        Write-Host "  скопирован lib\$relative"
    }
    foreach ($package in $Packages) {
        $init = Join-Path $Folder "$package\__init__.py"
        if (-not (Test-Path -LiteralPath $init)) {
            Set-Content -LiteralPath $init -Value "# namespace package, created by the F95Checker russian patch" -Encoding UTF8
            Write-Host "  добавлен lib\$package\__init__.py"
        }
    }
}

$sourceLanguages = Join-Path $Root "resources\languages"
$targetLanguages = Join-Path $App "resources\languages"
if (Test-Path -LiteralPath $sourceLanguages) {
    New-Item -ItemType Directory -Force -Path $targetLanguages | Out-Null
    Copy-Item -Path (Join-Path $sourceLanguages "*") -Destination $targetLanguages -Recurse -Force
    Write-Host "Скопирован пакет перевода: resources\languages"
}

Write-Host ""
Write-Host "Готово! Запускайте F95Checker.exe — интерфейс будет на русском." -ForegroundColor Green
Write-Host "Если система не на русском, переключите язык: Настройки -> Интерфейс -> Язык -> Русский."
Write-Host "Откат: запустите этот файл с параметром -Restore"
