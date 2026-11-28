# Bridge setup: installs everything and puts a Bridge shortcut on your desktop.
# Run it by double-clicking "Setup.bat". Safe to run again: finished steps are skipped,
# so running it again later also updates the Python packages.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"     # makes Invoke-WebRequest much faster
Set-Location $PSScriptRoot
$Root = $PSScriptRoot
$Steps = 8
$NeedReboot = $false

function Step($n, $text) { Write-Host ""; Write-Host "[$n/$Steps] $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "      $text" -ForegroundColor Green }
function Note($text) { Write-Host "      $text" -ForegroundColor Yellow }
function Fail($text) {
    Write-Host ""; Write-Host "  Setup stopped: $text" -ForegroundColor Red
    Write-Host "  Fix that, then double-click Setup.bat again. Finished steps will be skipped." -ForegroundColor Red
    exit 1
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}
function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Winget-Install($id) {
    if (-not (Has "winget")) {
        Fail "winget is missing. Install 'App Installer' from the Microsoft Store, then try again."
    }
    winget install -e --id $id --silent --accept-package-agreements --accept-source-agreements | Out-Host
    Refresh-Path
}

Write-Host "Bridge setup" -ForegroundColor White
Write-Host "This takes 10-20 minutes the first time, mostly downloads (about 6 GB)."

# -- 1. Python 3.12 ---------------------------------------------------
Step 1 "Python 3.12"
function Find-Python {
    if (Has "py") {
        try {
            $p = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null)
            if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() }
        } catch {}
    }
    $guess = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if (Test-Path $guess) { return $guess }
    return $null
}
$Python = Find-Python
if (-not $Python) {
    Note "Installing Python 3.12 (3.13 doesn't work yet with the Hebrew voice)..."
    Winget-Install "Python.Python.3.12"
    $Python = Find-Python
    if (-not $Python) { Fail "Python 3.12 didn't install. Get it from python.org/downloads and run setup again." }
}
Ok "Python: $Python"

# -- 2. Ollama + translation model ------------------------------------
Step 2 "Ollama and the translation model (gemma3:4b, about 3.3 GB)"
function Find-Ollama {
    if (Has "ollama") { return (Get-Command ollama).Source }
    $guess = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $guess) { return $guess }
    return $null
}
$Ollama = Find-Ollama
if (-not $Ollama) {
    Note "Installing Ollama..."
    Winget-Install "Ollama.Ollama"
    $Ollama = Find-Ollama
    if (-not $Ollama) { Fail "Ollama didn't install. Get it from ollama.com and run setup again." }
}
function Ollama-Up {
    # 127.0.0.1, not localhost: localhost can resolve to IPv6 (::1) while Ollama listens on IPv4 only
    try { $r = Invoke-WebRequest "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3; return ($r.StatusCode -eq 200) } catch { return $false }
}
if (-not (Ollama-Up)) {
    # Right after installing, the Ollama app is often still starting its server. Give it time,
    # and only start one ourselves if nothing shows up.
    Note "Waiting for Ollama to start (up to 2 minutes the first time)..."
    for ($i = 0; $i -lt 20 -and -not (Ollama-Up); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Ollama-Up)) {
        $App = Join-Path (Split-Path $Ollama) "ollama app.exe"
        if (Test-Path $App) { Start-Process -FilePath $App } else { Start-Process -FilePath $Ollama -ArgumentList "serve" -WindowStyle Hidden }
        for ($i = 0; $i -lt 100 -and -not (Ollama-Up); $i++) { Start-Sleep -Seconds 1 }
    }
    if (-not (Ollama-Up)) { Fail "Ollama is installed but not answering. Open the Ollama app once, then run setup again." }
}
& $Ollama pull gemma3:4b
if ($LASTEXITCODE -ne 0) { Fail "Couldn't download gemma3:4b. Check your internet connection." }
Ok "Ollama is ready"

# -- 3. VB-Cable (the virtual microphone your call app will listen to) -
Step 3 "VB-Cable virtual microphone"
function Has-Cable { [bool](Get-CimInstance Win32_SoundDevice | Where-Object { $_.Name -like "*VB-Audio*" }) }
if (Has-Cable) {
    Ok "Already installed"
} else {
    Note "Downloading the free driver from vb-audio.com..."
    $tmp = Join-Path $env:TEMP "bridge-vbcable"
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $tmp | Out-Null
    $zip = Join-Path $tmp "vbcable.zip"
    Invoke-WebRequest "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath $tmp -Force
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "*ARM64*" } else { "*x64*" }
    $exe = Get-ChildItem $tmp -Recurse -Filter "VBCABLE_Setup*.exe" | Where-Object { $_.Name -like $arch } | Select-Object -First 1
    if (-not $exe) { Fail "The VB-Cable download looks different than expected. Install it by hand from vb-audio.com/Cable." }
    Note "Windows will ask for permission (it's a sound driver). Click Yes."
    try { Start-Process -FilePath $exe.FullName -ArgumentList "-i", "-h" -Verb RunAs -Wait } catch {}
    if (-not (Has-Cable)) {
        Note "If a VB-Cable window opens, click 'Install Driver', then close it."
        try { Start-Process -FilePath $exe.FullName -Verb RunAs -Wait } catch {}
    }
    if (Has-Cable) { Ok "Installed. Restart your PC once setup finishes." } else { Note "Couldn't confirm VB-Cable. If it's missing after a restart, install it from vb-audio.com/Cable." }
    $NeedReboot = $true
}

# -- 4. Bridge's own environment --------------------------------------
Step 4 "Bridge's Python packages (about 1 GB)"
$Venv = Join-Path $Root ".venv"
$VPy = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VPy)) { & $Python -m venv $Venv }
& $VPy -m pip install --upgrade pip --quiet
& $VPy -m pip install -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { Fail "Installing packages failed. Check your internet connection." }
Ok "Packages installed"

# -- 5. Graphics card ------------------------------------------------
Step 5 "Graphics card"
$Gpu = Has "nvidia-smi"
if ($Gpu) {
    & $VPy -m pip install -r (Join-Path $Root "requirements-gpu.txt")
    if ($LASTEXITCODE -ne 0) { Fail "Installing the NVIDIA libraries failed." }
    & $VPy -c "import config; config.save(WHISPER_DEVICE='cuda', WHISPER_COMPUTE='int8_float16', WHISPER_MODEL='large-v3-turbo')"
    Ok "NVIDIA GPU found, using it"
} else {
    & $VPy -c "import config; config.save(WHISPER_DEVICE='cpu', WHISPER_COMPUTE='int8', WHISPER_MODEL='small')"
    Note "No NVIDIA GPU found. Using the CPU with a smaller model: it works, but slower and less accurate."
}

# -- 6. Models -------------------------------------------------------
Step 6 "Speech recognition and voices"
& $VPy (Join-Path $Root "prefetch.py")
if ($LASTEXITCODE -ne 0) { Fail "Downloading the models failed. Check your internet connection." }
Ok "Models ready, Bridge works offline from now on"

# -- 7. Shortcuts ----------------------------------------------------
Step 7 "Shortcuts"
$Shell = New-Object -ComObject WScript.Shell
$Targets = @(
    [Environment]::GetFolderPath("Desktop"),
    (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs")
)
foreach ($dir in $Targets) {
    $lnk = $Shell.CreateShortcut((Join-Path $dir "Bridge.lnk"))
    $lnk.TargetPath = Join-Path $Venv "Scripts\pythonw.exe"      # pythonw: no black console window
    $lnk.Arguments = '-X utf8 "' + (Join-Path $Root "app.py") + '"'      # UTF-8 mode: Arabic/Hebrew files read correctly
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = Join-Path $Root "assets\bridge.ico"
    $lnk.Description = "Live interpreter for calls"
    $lnk.Save()
}
Ok "Bridge is on your desktop and in the Start menu"

# -- 8. Done ---------------------------------------------------------
Step 8 "Last thing, in your call apps"
Write-Host "      Set the MICROPHONE to 'CABLE Output (VB-Audio Virtual Cable)':"
Write-Host "        Zoom:              Settings > Audio > Microphone"
Write-Host "        WhatsApp Desktop:  Settings > Video & voice > Microphone"
Write-Host "        Browser calls:     the site's microphone picker"
Write-Host ""
if ($NeedReboot) {
    Write-Host "  Setup finished. Restart your PC once (for VB-Cable), then open Bridge from your desktop." -ForegroundColor Green
} else {
    Write-Host "  Setup finished. Starting Bridge: look for the pill at the top of your screen." -ForegroundColor Green
    Start-Process -FilePath (Join-Path $Venv "Scripts\pythonw.exe") -ArgumentList ('-X utf8 "' + (Join-Path $Root "app.py") + '"') -WorkingDirectory $Root
}
