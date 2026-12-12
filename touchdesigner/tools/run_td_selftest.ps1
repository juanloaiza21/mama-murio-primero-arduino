# Abre TouchDesigner UNA vez, ejecuta td_selftest.py solo (sin clics) y lo cierra.
# Prepara un .toe mínimo (el NewProject.toe de las muestras de TouchDesigner) al que se le
# añade un Execute DAT de arranque; para eso usa toeexpand / toecollapse.
#
#   powershell -File touchdesigner/tools/run_td_selftest.ps1 -Out C:\ruta\salida [-X -1900 -Y 30]
#
# -X / -Y: dónde abre la ventana (por omisión, a la izquierda del monitor principal).
param(
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$X = -1900,
    [int]$Y = 30,
    [int]$TimeoutS = 240,
    [switch]$PrepOnly
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$td = 'C:\Program Files\Derivative\TouchDesigner\bin'
if (Get-Process TouchDesigner -ErrorAction SilentlyContinue) { throw 'Ya hay un TouchDesigner abierto: ciérralo antes (solo debe haber una instancia).' }

$work = Join-Path $Out 'toe'
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $work, (Join-Path $Out 'shots') | Out-Null
Copy-Item "$td\..\Samples\Setup\Base\NewProject.toe" "$work\base.toe"
Push-Location $work
try {
    & "$td\toeexpand.exe" base.toe | Out-Null
    $dir = Join-Path $work 'base.toe.dir'

    # ventana fuera del monitor principal
    $app = Join-Path $dir '.application'
    (Get-Content $app -Raw) -replace 'posx=0 posy=0 sizex=1024 sizey=768', "posx=$X posy=$Y sizex=1500 sizey=900" | Set-Content $app -NoNewline

    # Execute DAT de arranque dentro de /project1
    $p1 = Join-Path $dir 'project1'
    New-Item -ItemType Directory -Force $p1 | Out-Null
    # onStart y onCreate: lo que dispare primero; `once` evita ejecutarlo dos veces.
    $py = @"
import os, traceback
OUTDIR = r'$Out\shots'

def _mark(name, text=''):
    try:
        with open(os.path.join(OUTDIR, name), 'a', encoding='utf-8') as f:
            f.write(text + '\n')
    except Exception:
        pass

def _arm(where):
    _mark('boot_marks.txt', 'callback ' + where)
    me.store('armed', me.fetch('armed', 0) + 1)
    if me.fetch('armed', 0) == 1:
        run("op('/project1/boot').module.go()", delayFrames=60)

def onStart():
    _arm('onStart')
    return

def onCreate():
    _arm('onCreate')
    return

def go():
    _mark('boot_marks.txt', 'go() empieza')
    try:
        globals().update(REPO=r'$repo', OUT=OUTDIR)
        exec(open(REPO + r'\touchdesigner\tools\td_selftest.py', encoding='utf-8').read(), globals())
    except Exception:
        _mark('boot_error.txt', traceback.format_exc())
"@
    $body = [Text.Encoding]::UTF8.GetBytes($py.Replace("`r`n", "`n"))
    $hdr = [byte[]](0x32, 0x0A, 0x2A) + [byte[]](0,0,0,1, 0,0,0,1, 0,0,0,1, 0,0,0,1, 0,0,0,2)
    $len = [BitConverter]::GetBytes([int]$body.Length); [Array]::Reverse($len)
    [IO.File]::WriteAllBytes("$p1\boot.text", [byte[]]($hdr + $len + $body))
    "DAT:execute`ntile 0 0 130 90`nflags =  viewer 1 parlanguage 0`ncolor 0.55 0.55 0.55 `nend`n" | Set-Content "$p1\boot.n" -NoNewline -Encoding ascii
    "?`nactive 0 1`nstart 0 1`ncreate 0 1`nexecuteloc 0 current`nfromop 17 `"`" me.parent()`ndefaultreadencoding 0 cp1252`n?`n" | Set-Content "$p1\boot.parm" -NoNewline -Encoding ascii
    # el .toc usa solo saltos de línea LF (con CRLF toecollapse no encuentra el último archivo)
    $toc = (Get-Content "$work\base.toe.toc" -Raw).TrimEnd() -replace "`r", ''
    [IO.File]::WriteAllText("$work\base.toe.toc", $toc + "`nproject1/boot.n`nproject1/boot.parm`nproject1/boot.text`n")
    & "$td\toecollapse.exe" base.toe | Out-Null
    # comprobación: el .toe resultante debe traer el DAT de arranque
    New-Item -ItemType Directory -Force "$work\check" | Out-Null
    Copy-Item base.toe "$work\check\check.toe"
    Set-Location "$work\check"
    & "$td\toeexpand.exe" check.toe | Out-Null
    if (-not (Test-Path "$work\check\check.toe.dir\project1\boot.text")) { throw 'El .toe preparado no contiene boot.text; no abro TouchDesigner.' }
} finally { Pop-Location }
if ($PrepOnly) { Write-Host "Preparado: $work\base.toe (no se abrió TouchDesigner)"; return }

Write-Host 'Abriendo TouchDesigner (una sola instancia)...'
$proc = Start-Process "$td\TouchDesigner.exe" -ArgumentList "`"$work\base.toe`"" -PassThru
if (-not $proc.WaitForExit($TimeoutS * 1000)) {
    Write-Host "Tiempo agotado ($TimeoutS s): cierro TouchDesigner."
    Stop-Process -Id $proc.Id -Force
}
$proc.Refresh()
Write-Host ("Código de salida de TouchDesigner: {0}; duró {1:n0} s" -f $(if ($proc.HasExited) { $proc.ExitCode } else { 'sigue vivo' }), ((Get-Date) - $proc.StartTime).TotalSeconds)
Write-Host "Terminó. Informes en $Out\shots (build.txt, session.txt, *.png)"
