<#
.SYNOPSIS
    Build Windows standalone binaries (PyInstaller) and NSIS installer for WardenDB.

.EXAMPLE
    .\build-win.ps1
    .\build-win.ps1 -Clean
    .\build-win.ps1 -SkipInstaller
    .\build-win.ps1 -Clean -SignViaFenrir
#>
[CmdletBinding()]
param(
    [switch]$Clean,
    [switch]$SkipInstaller,
    [switch]$SkipZip,
    [switch]$SignViaFenrir,
    [string]$FenrirHost = "ai_root_fenrir",
    [string]$SignReason = ""
)

$ErrorActionPreference = "Stop"

function Assert-ExitZero {
    param([string]$StepName)
    if ($LASTEXITCODE -ne 0) {
        throw "$StepName failed with exit code $LASTEXITCODE."
    }
}

function Invoke-FenrirAuthenticodeSign {
    param(
        [Parameter(Mandatory = $true)][string]$LocalFile,
        [Parameter(Mandatory = $true)][string]$FenrirHost,
        [Parameter(Mandatory = $true)][string]$Reason
    )

    if (-not (Test-Path $LocalFile)) {
        throw "Cannot sign missing file: $LocalFile"
    }

    $fileName = [System.IO.Path]::GetFileName($LocalFile)
    $guid = [System.Guid]::NewGuid().ToString("N")
    $remoteDir = "/tmp/wardendb-sign-$guid"
    $remoteIn = "$remoteDir/in-$fileName"
    $remoteOut = "$remoteDir/out-$fileName"
    $signedLocal = "$LocalFile.signed"
    $safeReason = $Reason -replace "'", "'`"'`"'"

    Write-Host "  Signing $fileName via $FenrirHost..." -ForegroundColor Cyan
    try {
        & ssh -o BatchMode=yes $FenrirHost "mkdir -p '$remoteDir'"
        Assert-ExitZero "ssh mkdir on $FenrirHost"

        & scp -o BatchMode=yes $LocalFile "${FenrirHost}:$remoteIn"
        Assert-ExitZero "scp upload to $FenrirHost"

        & ssh -o BatchMode=yes $FenrirHost "python3 /opt/holaryn-codesign/holaryn_codesign.py sign-local --in '$remoteIn' --out '$remoteOut' --reason '$safeReason'"
        Assert-ExitZero "holaryn_codesign sign-local for $fileName"

        if (Test-Path $signedLocal) { Remove-Item -Force $signedLocal }
        & scp -o BatchMode=yes "${FenrirHost}:$remoteOut" $signedLocal
        Assert-ExitZero "scp download from $FenrirHost"

        Move-Item -Force -Path $signedLocal -Destination $LocalFile

        $sig = Get-AuthenticodeSignature -FilePath $LocalFile
        if ($sig.Status -ne "Valid") {
            throw "Authenticode signature verification failed for ${LocalFile}: $($sig.Status) ($($sig.StatusMessage))"
        }
        $tsSubject = if ($sig.TimeStamperCertificate) { $sig.TimeStamperCertificate.Subject } else { "none" }
        Write-Host ("  Verified {0}: {1} (Timestamp: {2})" -f $fileName, $sig.SignerCertificate.Subject, $tsSubject) -ForegroundColor Green
    }
    finally {
        if (Test-Path $signedLocal) {
            Remove-Item -Force $signedLocal -ErrorAction SilentlyContinue
        }
        & ssh -o BatchMode=yes $FenrirHost "rm -rf '$remoteDir'" 2>$null | Out-Null
    }
}

function Find-Makensis {
    $cmd = Get-Command "makensis.exe" -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    $candidates = @(
        "${env:ProgramFiles(x86)}\NSIS\makensis.exe",
        "${env:ProgramFiles}\NSIS\makensis.exe",
        "${env:LOCALAPPDATA}\Programs\NSIS\makensis.exe"
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }
    return $null
}

Push-Location $PSScriptRoot
try {
    Write-Host "=== WardenDB Windows Build ===" -ForegroundColor Cyan

    $uvCmd = Get-Command "uv" -ErrorAction SilentlyContinue
    if (-not $uvCmd) {
        throw "uv was not found on PATH. Install uv first: https://docs.astral.sh/uv/"
    }

    if ($Clean) {
        Write-Host "[1/6] Cleaning previous build/ and dist/ directories..." -ForegroundColor Yellow
        if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
        if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }
    }

    Write-Host "[2/6] Syncing uv environment..." -ForegroundColor Cyan
    if (Test-Path ".venv") {
        & uv sync --frozen
    } else {
        & uv sync
    }
    Assert-ExitZero "uv sync"

    Write-Host "[3/6] Preparing baked version info, multi-res .ico, and version resources..." -ForegroundColor Cyan
    & uv run python packaging/windows/prepare_build.py
    Assert-ExitZero "prepare_build.py"

    $metaPath = Join-Path $PSScriptRoot "build\windows\build_meta.json"
    $meta = Get-Content $metaPath -Raw | ConvertFrom-Json
    $displayVer = $meta.display
    $baseVer = $meta.base
    $safeVer = $meta.safe_version
    $icoPath = $meta.ico_path

    Write-Host "Building version: $displayVer" -ForegroundColor Green

    Write-Host "[4/6] Building PyInstaller binaries (WardenDB.exe + wardendb-bridge.exe)..." -ForegroundColor Cyan
    & uv run --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/wardendb.spec
    Assert-ExitZero "PyInstaller"

    $bundleDir = Join-Path $PSScriptRoot "dist\WardenDB"
    $guiExe = Join-Path $bundleDir "WardenDB.exe"
    $bridgeExe = Join-Path $bundleDir "wardendb-bridge.exe"
    if (-not (Test-Path $guiExe) -or -not (Test-Path $bridgeExe)) {
        throw "Expected executables were not created under $bundleDir."
    }

    $effectiveReason = if ($SignReason) { $SignReason } else { "WardenDB $displayVer Windows release" }
    if ($SignViaFenrir) {
        Write-Host "[4b/6] Signing Windows executables via $FenrirHost..." -ForegroundColor Cyan
        Invoke-FenrirAuthenticodeSign -LocalFile $guiExe -FenrirHost $FenrirHost -Reason $effectiveReason
        Invoke-FenrirAuthenticodeSign -LocalFile $bridgeExe -FenrirHost $FenrirHost -Reason $effectiveReason
    }

    $artifacts = @($guiExe, $bridgeExe)

    if (-not $SkipZip) {
        Write-Host "[5/6] Creating portable ZIP archive..." -ForegroundColor Cyan
        $zipPath = Join-Path $PSScriptRoot "dist\WardenDB-$safeVer-win-x64.zip"
        if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
        Compress-Archive -Path "$bundleDir\*" -DestinationPath $zipPath -CompressionLevel Optimal
        $artifacts += $zipPath
    } else {
        Write-Host "[5/6] Skipping portable ZIP (-SkipZip)." -ForegroundColor DarkGray
    }

    if (-not $SkipInstaller) {
        $makensis = Find-Makensis
        if (-not $makensis) {
            throw "makensis.exe (NSIS) not found. Install NSIS (e.g. 'choco install nsis' or 'winget install NSIS.NSIS') or pass -SkipInstaller."
        }
        Write-Host "[6/6] Building NSIS installer using $makensis..." -ForegroundColor Cyan
        $installerOut = Join-Path $PSScriptRoot "dist\WardenDB-Setup-$safeVer-win-x64.exe"
        $nsiScript = Join-Path $PSScriptRoot "packaging\windows\installer.nsi"
        $licenseFile = Join-Path $PSScriptRoot "LICENSE"
        & $makensis `
            "/DAPP_VERSION=$displayVer" `
            "/DAPP_BASE_VERSION=$baseVer" `
            "/DSOURCE_DIR=$bundleDir" `
            "/DICON_FILE=$icoPath" `
            "/DLICENSE_FILE=$licenseFile" `
            "/DOUT_FILE=$installerOut" `
            $nsiScript
        Assert-ExitZero "NSIS makensis"
        if ($SignViaFenrir) {
            Write-Host "[6b/6] Signing NSIS installer via $FenrirHost..." -ForegroundColor Cyan
            Invoke-FenrirAuthenticodeSign -LocalFile $installerOut -FenrirHost $FenrirHost -Reason $effectiveReason
        }
        $artifacts += $installerOut
    } else {
        Write-Host "[6/6] Skipping NSIS installer (-SkipInstaller)." -ForegroundColor DarkGray
    }

    Write-Host "`n=== Build Succeeded ===" -ForegroundColor Green
    foreach ($art in $artifacts) {
        $item = Get-Item $art
        $mb = [math]::Round($item.Length / 1MB, 2)
        Write-Host ("  - {0} ({1} MB)" -f $item.FullName, $mb)
    }
    Write-Host "`nTest the binaries:" -ForegroundColor Cyan
    Write-Host "  Tray app:    `"$guiExe`" --demo-sqlite --show-monitor"
    Write-Host "  Stdio bridge:`"$bridgeExe`" --help"
}
finally {
    Pop-Location
}
