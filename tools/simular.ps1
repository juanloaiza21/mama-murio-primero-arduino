# Abre el reproductor con el Arduino emulado (firmware real en simavr). Desde un clon recien
# hecho prepara lo que falte: dependencias de Python, firmware compilado y cortos de prueba.
#
#   powershell -File tools\simular.ps1                    # en el monitor principal
#   powershell -File tools\simular.ps1 -Pantalla 1        # en el segundo monitor
#
# Hace falta antes: Python 3.9 o mas, ffmpeg, Git for Windows y simavr (tools/build_simavr.sh).
param(
    [int]$Pantalla = 0,
    [string]$Camara = 'prueba',     # 'prueba' (sintetica), 'no', o el numero del dispositivo
    [switch]$SoloPreparar
)
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
$env:PYTHONIOENCODING = 'utf-8'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repo

function Stop-Con($mensaje) { Write-Host $mensaje; exit 1 }
function Confirm-Ok($paso) { if ($LASTEXITCODE -ne 0) { Stop-Con "Fallo: $paso" } }

& python --version
Confirm-Ok 'no encuentro Python (winget install Python.Python.3.12)'
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Stop-Con 'Falta ffmpeg (winget install Gyan.FFmpeg)' }

& python -m pip install --quiet --disable-pip-version-check -r player\requirements.txt
Confirm-Ok 'dependencias de Python'

if (-not (Test-Path firmware\.pio\build\uno\firmware.elf)) {
    Write-Host 'Compilando el firmware (la primera vez descarga la plataforma AVR)...'
    & python -m pip install --quiet --disable-pip-version-check platformio
    Confirm-Ok 'instalar PlatformIO'
    & python -m platformio run -d firmware
    Confirm-Ok 'pio run'
}

if (-not (Get-ChildItem media\shorts -Filter *.mp4 -ErrorAction SilentlyContinue)) {
    $bash = Join-Path (Split-Path (Split-Path (Get-Command git).Source)) 'bin\bash.exe'
    if (-not (Test-Path $bash)) { Stop-Con 'Falta Git Bash para generar los cortos de prueba' }
    & $bash tools/make_test_shorts.sh
    Confirm-Ok 'generar los cortos de prueba'
}

if ($SoloPreparar) { Write-Host 'Preparado.'; exit 0 }
& python player\papa_player.py --arduino-emulado --camara $Camara --pantalla $Pantalla
exit $LASTEXITCODE
