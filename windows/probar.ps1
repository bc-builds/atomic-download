# Instala con la interfaz de verdad, usa la app, la cierra y la desinstala. Deja capturas en capturas\
param([string]$Instalador)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type 'using System;using System.Runtime.InteropServices;public class V{[DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);[DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h, int[] r);}'
New-Item -ItemType Directory -Force capturas | Out-Null
function Captura($n) {
  $r = [Windows.Forms.Screen]::PrimaryScreen.Bounds
  $b = New-Object Drawing.Bitmap $r.Width, $r.Height
  [Drawing.Graphics]::FromImage($b).CopyFromScreen(0, 0, 0, 0, $b.Size)
  $b.Save("$pwd\capturas\$n.png")
}
function Esperar($que, $s, [scriptblock]$c) {
  for ($i = 0; $i -lt $s * 2; $i++) { if (& $c) { Write-Host "ok: $que ($($i / 2) s)"; return }; Start-Sleep -Milliseconds 500 }
  Captura "fallo"; throw "No ha pasado: $que"
}
function Responde { try { (Invoke-RestMethod http://127.0.0.1:8765/api/config -TimeoutSec 2).app -eq 'atomic-download' } catch { $false } }
# por proceso: preguntarle por HTTP la mantendría despierta
function Procesos { @(Get-CimInstance Win32_Process -Filter "Name='Atomic Download.exe'" | Where-Object { $_.ExecutablePath -like "$app\*" }).Count }
function Ventana { Get-Process 'Atomic Download' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq 'Atomic Download' } | Select-Object -First 1 }
function Asistente { Get-Process | Where-Object { $_.MainWindowTitle -like '*Atomic Download*' -and $_.ProcessName -like 'Atomic-Download-Instalador*' } | Select-Object -First 1 }
function Intro { [V]::SetForegroundWindow((Asistente).MainWindowHandle) | Out-Null; Start-Sleep -Milliseconds 400; [Windows.Forms.SendKeys]::SendWait('{ENTER}') }

$app = "$env:LOCALAPPDATA\Programs\Atomic Download"
$datos = "$env:LOCALAPPDATA\Atomic Download"
$proc = Start-Process $Instalador -PassThru
Esperar 'se abre el instalador' 60 { Asistente }
Start-Sleep 2; Captura '1-inicio'
Intro
Start-Sleep 2; Captura '2-instalando-a'
Start-Sleep 4; Captura '2-instalando-b'
# los accesos directos se crean al final, con todo ya copiado
$menu = "$([Environment]::GetFolderPath('Programs'))\Atomic Download.lnk"
Esperar 'termina de instalar' 240 { Test-Path $menu }
Start-Sleep 5; Captura '3-listo'
foreach ($c in "$([Environment]::GetFolderPath('Desktop'))\Atomic Download.lnk", $menu) {
  if (-not (Test-Path $c)) { throw "Falta el acceso directo $c" }
}
$anclable = Get-StartApps | Where-Object { $_.AppID -eq 'AtomicDownload.App' }
if ($anclable.Name -ne 'Atomic Download') { throw 'Windows no la reconoce como app: no se podria anclar' }
Write-Host 'ok: Windows la reconoce como app y se puede anclar'
[Windows.Forms.Clipboard]::SetText('mira https://example.com/pegado-solo')
Intro
try {
  Esperar 'la app responde' 60 { Responde }
  Start-Sleep 3; Captura '4-app-a'; Start-Sleep 9; Captura '4-app-b'
  Esperar 'abre su propia ventana' 20 { Ventana }
  $r = New-Object int[] 4; [V]::GetWindowRect((Ventana).MainWindowHandle, $r) | Out-Null
  $s = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
  Write-Host "ventana: $r / pantalla: $s"
  if ($r[0] -lt -8 -or $r[1] -lt 0 -or $r[2] -gt $s.Right + 8 -or $r[3] -gt $s.Bottom + 8) { Captura 'fallo'; throw 'La ventana se sale de la pantalla' }
  if (Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like '*--app=*' }) { throw 'Ha abierto Edge' }
  $carpeta = (Invoke-RestMethod http://127.0.0.1:8765/api/config).carpeta
  $env:PYTHONUTF8 = 1
  & "$app\python\python.exe" windows\probar.py 8765 $carpeta
  if ($LASTEXITCODE) { throw 'Ha fallado la descarga de prueba' }
  Start-Sleep 7; Captura '5-descargas'

  $c = @([Windows.Forms.Clipboard]::GetFileDropList())
  if ($c.Count -ne 2 -or @($c | Where-Object { $_ -like "$carpeta\junto-*Discord.mp4" -and (Test-Path -LiteralPath $_) }).Count -ne 2) { throw "En el portapapeles hay: $c" }
  Write-Host 'ok: los dos videos de la tanda estan copiados'

  $lista = (Invoke-WebRequest http://127.0.0.1:8765/api/trabajos).Content | ConvertFrom-Json
  Invoke-RestMethod "http://127.0.0.1:8765/api/trabajos/$($lista[0].id)/carpeta" -Method Post -ContentType application/json -Body '{}' | Out-Null
  $shell = New-Object -ComObject Shell.Application
  Esperar 'abre la carpeta con el archivo seleccionado' 20 {
    @($shell.Windows() | Where-Object { $_.Document.Folder.Self.Path -eq $carpeta -and $_.Document.SelectedItems().Count -eq 1 }).Count -gt 0
  }
  Start-Sleep 1; Captura '6-carpeta'
  $shell.Windows() | Where-Object { $_.Document.Folder.Self.Path -eq $carpeta } | ForEach-Object { $_.Quit() }

  Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`"" -Wait
  $n = Procesos
  if ($n -ne 1) { throw "Al abrirla dos veces hay $n copias" }
  Write-Host 'ok: abrirla dos veces no la duplica'

  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrar la ventana se cierra la app' 60 { (Procesos) -eq 0 }

  Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`""
  Esperar 'se vuelve a abrir' 60 { Responde }
  $crudo = (Invoke-WebRequest http://127.0.0.1:8765/api/trabajos).Content
  $guardados = $crudo | ConvertFrom-Json   # Invoke-RestMethod entrega la lista como un solo objeto
  if ($guardados.Count -ne 5 -or ($guardados.estado -ne 'listo')) { throw "No recuerda el historial: $crudo" }
  Write-Host 'ok: recuerda el historial'
  Start-Process $Instalador '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
  if (-not (Test-Path "$app\python\Atomic Download.exe")) { throw 'Ha fallado instalar encima' }
  Write-Host 'ok: se instala encima con la app abierta'
} finally {
  if (Test-Path "$datos\registro.txt") { Write-Host '--- registro'; Get-Content "$datos\registro.txt" -Encoding utf8 }
}
Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
Esperar 'se desinstala' 60 { -not (Test-Path "$app\python") }
Esperar 'no deja restos en AppData' 30 { -not (Test-Path $datos) }
Esperar 'quita los accesos directos' 30 { -not (Test-Path $menu) }
if (-not (Get-ChildItem $carpeta -Filter *.mp4)) { throw 'Ha borrado los videos' }
Write-Host 'TODO BIEN'
