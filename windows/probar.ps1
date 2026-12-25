# Instala con la interfaz de verdad, usa la app, la cierra y la desinstala. Deja capturas en capturas\
param([string]$Instalador)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type 'using System;using System.Runtime.InteropServices;public class V{[DllImport("user32.dll")]public static extern bool SetForegroundWindow(IntPtr h);[DllImport("user32.dll")]public static extern bool GetWindowRect(IntPtr h, int[] r);[DllImport("user32.dll")]public static extern bool RegisterHotKey(IntPtr h, int id, uint m, uint k);[DllImport("user32.dll")]public static extern bool UnregisterHotKey(IntPtr h, int id);[DllImport("user32.dll")]public static extern void keybd_event(byte k, byte s, uint f, UIntPtr e);}'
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

function Api($ruta, $datos) { Invoke-RestMethod "http://127.0.0.1:8765/api/$ruta" -Method Post -ContentType application/json -Body ($datos | ConvertTo-Json) | Out-Null }
function Lista { (Invoke-WebRequest http://127.0.0.1:8765/api/trabajos).Content | ConvertFrom-Json }
function Teclas { foreach ($k in $args) { [V]::keybd_event($k, 0, 0, [UIntPtr]::Zero) }; Start-Sleep -Milliseconds 100; foreach ($k in $args) { [V]::keybd_event($k, 0, 2, [UIntPtr]::Zero) } }
function Arranque { (Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Run).'Atomic Download' }
function Matar { Get-CimInstance Win32_Process -Filter "Name='Atomic Download.exe'" | Where-Object { $_.ExecutablePath -like "$app\*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep 2 }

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

  # --- atajo y segundo plano
  Esperar 'vuelve su ventana' 30 { Ventana }
  if (Arranque) { throw 'Arranca con Windows sin haberlo pedido' }

  # --- patrocinios, con SponsorBlock de verdad
  & "$app\python\python.exe" windows\patrocinio.py $app
  if ($LASTEXITCODE) { throw 'patrocinio.py' }
  Write-Host 'ok: quita el patrocinio'

  # --- buscar en YouTube de verdad. A veces YouTube no deja a GitHub: se apunta, no es un fallo de la app
  try {
    $r = (Invoke-WebRequest http://127.0.0.1:8765/api/buscar -Method Post -ContentType application/json -Body '{"texto":"big buck bunny"}' -TimeoutSec 60).Content
    $v = @($r | ConvertFrom-Json)
    Write-Host "busqueda real: $($v.Count) videos; $($v[0].titulo) / $($v[0].autor) / $($v[0].duracion) s / $($v[0].visitas) visitas"
    Write-Host "miniatura: $((Invoke-WebRequest $v[0].miniatura -TimeoutSec 20).StatusCode)"
  } catch { Write-Host "busqueda real: YouTube no ha querido. $_" }
  $lista = $null
  foreach ($id in 'PLBB231211A4F62143', 'PLzH6n4zXuckpfMu_4Ff8E7Z1behQks5ba', 'PLt5yu3-wZAlSLRHmI1qNm0wjyVNWw1pCU') {
    try {
      $r = (Invoke-WebRequest http://127.0.0.1:8765/api/info -Method Post -ContentType application/json -Body "{`"url`":`"https://www.youtube.com/playlist?list=$id`"}" -TimeoutSec 90).Content | ConvertFrom-Json
      Write-Host "lista real: $($r.titulo), $($r.entradas.Count) para elegir de $($r.total); $($r.entradas[0].titulo) / $($r.entradas[0].duracion) s / $($r.entradas[0].url)"
      $lista = $id; break
    } catch { Write-Host "lista real: $id no. $_ $($_.ErrorDetails.Message)" }
  }
  # --- Spotify de verdad; tambien se apunta sin mas
  foreach ($u in 'album/4yP0hdKOZPNshxUOjY0cZj', 'playlist/37i9dQZF1DX4o1oenSJRJd', 'playlist/78Lg6HmUqlTnmipvNxc536', 'artist/0gxyHStUsqpMadRV0Di1Qt', 'track/4cOdK2wGLETKBW3PvgPWqT') {
    try {
      $c = Get-Date
      $r = (Invoke-WebRequest http://127.0.0.1:8765/api/info -Method Post -ContentType application/json -Body "{`"url`":`"https://open.spotify.com/$u`"}" -TimeoutSec 120).Content | ConvertFrom-Json
      Write-Host "spotify: $u $($r.titulo), $($r.cantidad); $($r.musica | ConvertTo-Json -Compress) en $([int]((Get-Date) - $c).TotalSeconds) s $($r.url)"
      $e = @($r.entradas)[0]; if ($e) { $f = [regex]::Match($e.url, '&f=([^&]+)').Groups[1].Value; if ($f) { Write-Host "spotify caratula: $([uri]::UnescapeDataString($f)) $((Invoke-WebRequest ([uri]::UnescapeDataString($f))).RawContentLength) bytes" } }
      $r.entradas | Where-Object duda | ForEach-Object { Write-Host "spotify dudosa: $($_.titulo) => $($_.duda) ($($_.duracion) s)" }
      $r.entradas | Select-Object -First 3 | ForEach-Object { Write-Host "spotify sale: $($_.titulo) => $($_.autor) $($_.duracion) s" }
    } catch { Write-Host "spotify: $u no. $_ $($_.ErrorDetails.Message)" }
  }
  # una cancion de una lista, de verdad: YouTube suele cerrarle la puerta a GitHub, asi que solo se apunta
  $id = $null
  try {
    $antes = @(Get-ChildItem $carpeta -Filter *.mp3).FullName
    $r = (Invoke-WebRequest http://127.0.0.1:8765/api/info -Method Post -ContentType application/json -Body '{"url":"https://open.spotify.com/playlist/78Lg6HmUqlTnmipvNxc536"}' -TimeoutSec 60).Content | ConvertFrom-Json
    $v = @($r.entradas | Where-Object { -not $_.duda })[1]
    $id = @(Invoke-RestMethod http://127.0.0.1:8765/api/varios -Method Post -ContentType application/json -Body (@{ videos = @(@{ url = $v.url; titulo = $v.titulo; miniatura = $v.miniatura }); calidad = 'audio' } | ConvertTo-Json -Depth 4))[0].id
    for ($i = 0; $i -lt 120; $i++) { $x = @(Lista) | Where-Object id -eq $id; if ($x.estado -in 'listo', 'error') { break }; Start-Sleep 0.5 }
    Write-Host "spotify baja: $($x.titulo) $($x.estado) $($x.error)"
    $nuevo = Get-ChildItem $carpeta -Filter *.mp3 | Where-Object { $_.FullName -notin $antes } | Select-Object -First 1
    if ($nuevo) {
      $ffm = (Get-ChildItem "$app\python" -Recurse -Filter 'ffmpeg*.exe' | Select-Object -First 1).FullName
      (& $ffm -hide_banner -i $nuevo.FullName 2>&1 | Out-String) -split "`n" | Where-Object { $_ -match 'title|artist|Duration|Video' } | ForEach-Object { Write-Host "spotify mp3: $($_.Trim())" }
      Remove-Item -LiteralPath $nuevo.FullName
    }
  } catch { Write-Host "spotify baja: no. $_" }
  $global:LASTEXITCODE = 0
  if ($id) { Invoke-RestMethod "http://127.0.0.1:8765/api/trabajos/$id" -Method Delete | Out-Null }
  [V]::SetForegroundWindow((Ventana).MainWindowHandle) | Out-Null; Start-Sleep 1
  [Windows.Forms.SendKeys]::SendWait('^abig buck bunny{ENTER}'); Start-Sleep 12; Captura '7-busqueda'
  [Windows.Forms.SendKeys]::SendWait("^ahttps://www.youtube.com/playlist?list=$lista{ENTER}"); Start-Sleep 12
  [Windows.Forms.SendKeys]::SendWait('{TAB}{TAB}{TAB}{TAB}{TAB}'); Start-Sleep 1; Captura '7-lista'
  [V]::SetForegroundWindow((Ventana).MainWindowHandle) | Out-Null; Start-Sleep 1
  [Windows.Forms.SendKeys]::SendWait('+{TAB}+{TAB}+{TAB}+{TAB}+{TAB}^ahttps://open.spotify.com/album/4yP0hdKOZPNshxUOjY0cZj{ENTER}'); Start-Sleep 15; Captura '7-spotify'

  # --- solo un trozo, con otra cosa delante: avisa aunque no haya atajo
  $web = Start-Process python "-m http.server 9123 --bind 127.0.0.1 --directory `"$carpeta`"" -PassThru -WindowStyle Hidden
  $mp4 = (Get-ChildItem $carpeta -Filter raro*.mp4 | Select-Object -First 1).Name
  Start-Sleep 2
  # el Windows de GitHub viene en No molestar: Win+N deja el foco en el boton que lo quita
  Teclas 0x5B 0x4E; Start-Sleep 3; Teclas 0x0D; Start-Sleep 1; Teclas 0x1B; Start-Sleep 1
  Teclas 0x5B 0x44; Start-Sleep 2
  Api trabajos @{ url = "http://127.0.0.1:9123/$([uri]::EscapeDataString($mp4))"; calidad = 'max'; titulo = 'Un trozo'; trozo = @(0.5, 1.5) }
  Esperar 'baja solo un trozo' 60 { @(Lista).Count -eq 6 -and @(Lista)[-1].estado -in 'listo', 'error' }
  Start-Sleep 2; Captura '7-aviso-sin-atajo'
  $t = @(Lista)[-1]
  $f = @(Get-ChildItem -LiteralPath $carpeta -Filter '*0m00.5s-0m01.5s.mp4')
  if ($t.estado -ne 'listo' -or $f.Count -ne 1) { throw "Trozo: $($t.error) $($t.detalle) $f" }
  $ff = (Get-ChildItem "$app\python" -Recurse -Filter 'ffmpeg*.exe' | Select-Object -First 1).FullName
  $dura = [regex]::Match((& $ff -hide_banner -i $f[0].FullName 2>&1 | Out-String), 'Duration: 00:00:([\d.]+)').Groups[1].Value
  $global:LASTEXITCODE = 0   # ffmpeg sin salida siempre da 1, y seria el resultado de toda la prueba
  if ([math]::Abs([double]$dura - 1) -gt 0.1) { throw "El trozo dura $dura" }
  Write-Host "ok: el trozo dura lo que tiene que durar ($dura s)"
  Invoke-RestMethod "http://127.0.0.1:8765/api/trabajos/$($t.id)" -Method Delete | Out-Null
  Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`"" -Wait
  Api ajustes @{ atajo = $true; calidadAtajo = 'max' }
  if ((Arranque) -notlike '*--fondo') { throw "Arranque con Windows: $(Arranque)" }
  Start-Sleep 1; Captura '7-ajustes'
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrar se esconde' 15 { -not (Ventana) }
  Start-Sleep 20
  if ((Procesos) -ne 1) { throw 'Escondida, se ha cerrado sola' }
  Write-Host 'ok: sigue en segundo plano'
  Api ajustes @{ carpeta = "$env:USERPROFILE\Videos\Otra carpeta" }
  [Windows.Forms.Clipboard]::SetText("mira http://127.0.0.1:9123/$([uri]::EscapeDataString($mp4))")
  Teclas 0x11 0x12 0x44
  Start-Sleep -Milliseconds 1200; Captura '8-aviso-a'
  Esperar 'el atajo baja el enlace copiado' 60 { @(Lista).Count -eq 6 -and @(Lista | Where-Object { $_.estado -ne 'listo' }).Count -eq 0 }
  Start-Sleep 2; Captura '8-aviso-b'; Teclas 0x5B 0x4E; Start-Sleep 3; Captura '8-avisos'; Teclas 0x1B; Start-Sleep 1
  $t = @(Lista)[-1]
  $f = @(Get-ChildItem "$env:USERPROFILE\Videos\Otra carpeta" -File)
  if ($f.Count -ne 1) { throw "En la carpeta nueva hay: $f" }
  $c = @([Windows.Forms.Clipboard]::GetFileDropList())
  if ($c.Count -ne 1 -or $c[0] -ne $f[0].FullName) { throw "El atajo ha copiado: $c" }
  Write-Host 'ok: guarda en la carpeta elegida y lo copia'
  Api "trabajos/$($t.id)/borrar" @{}
  $papelera = @((New-Object -ComObject Shell.Application).NameSpace(10).Items() | ForEach-Object { $_.Name })
  if ((Test-Path -LiteralPath $f[0].FullName) -or @(Lista).Count -ne 5 -or -not ($papelera -like 'raro*')) { throw "Borrar: papelera = $papelera" }
  Write-Host 'ok: borrar lo manda a la papelera'

  # --- otras teclas y GIF
  [Windows.Forms.Clipboard]::SetText("http://127.0.0.1:9123/$([uri]::EscapeDataString($mp4))")
  Api ajustes @{ teclas = 'Ctrl+Alt+K' }
  Teclas 0x11 0x12 0x44; Start-Sleep 3
  if (@(Lista).Count -ne 5) { throw 'Las teclas viejas siguen funcionando' }
  if (-not [V]::RegisterHotKey([IntPtr]::Zero, 9, 3, 0x4C)) { throw 'No puedo ocupar Ctrl+Alt+L' }
  $dicho = ''; try { Api ajustes @{ teclas = 'Ctrl+Alt+L' } } catch { $dicho = "$_" }
  [V]::UnregisterHotKey([IntPtr]::Zero, 9) | Out-Null
  if ($dicho -notlike '*Otro programa ya usa*') { throw "Teclas ocupadas: $dicho" }
  Teclas 0x11 0x12 0x4B
  Esperar 'las teclas nuevas funcionan, y siguen tras elegir unas ocupadas' 60 { @(Lista).Count -eq 6 -and @(Lista | Where-Object { $_.estado -ne 'listo' }).Count -eq 0 }
  Api "trabajos/$(@(Lista)[-1].id)/gif" @{ desde = 0.5; dura = 1 }
  Esperar 'hace el GIF' 60 { @(Lista).Count -eq 7 -and @(Lista)[-1].estado -eq 'listo' }
  Start-Sleep 1
  $c = @([Windows.Forms.Clipboard]::GetFileDropList())
  if ($c.Count -ne 1 -or $c[0] -notlike '*GIF.gif' -or (Get-Item -LiteralPath $c[0]).Length -lt 1000) { throw "GIF copiado: $c" }
  Write-Host 'ok: el GIF queda copiado'
  Api ajustes @{ teclas = 'Ctrl+Alt+D' }

  # --- Atomic Sub, la de verdad
  function ConSub { (Invoke-RestMethod http://127.0.0.1:8765/api/config).atomicSub }
  function Sub { try { (Invoke-RestMethod http://127.0.0.1:8775/api/estado -TimeoutSec 3).archivos } catch { -1 } }
  $v = @(Lista)[-2]
  if (ConSub) { throw 'Ve Atomic Sub sin estar' }
  $r = try { Api "trabajos/$($v.id)/traducir" @{}; 'nada' } catch { "$_" }
  if ($r -notlike '*Atomic Sub*') { throw "Sin Atomic Sub dice: $r" }
  Invoke-WebRequest https://github.com/bc-builds/atomic-sub/releases/download/v0.2.7/Atomic-Sub-Instalador-0.2.7.exe -OutFile "$env:TEMP\sub.exe" -MaximumRetryCount 3 -RetryIntervalSec 5
  Start-Process "$env:TEMP\sub.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
  if (-not (ConSub)) { throw 'No ve Atomic Sub' }
  Write-Host 'ok: detecta Atomic Sub'
  Api "trabajos/$($v.id)/traducir" @{}
  Esperar 'Atomic Sub se abre con el video' 60 { (Sub) -eq 1 }
  Start-Sleep 9; Captura '8-atomic-sub'
  $otro = @(Lista | Where-Object { $_.calidad -eq 'max' -and $_.id -ne $v.id })[0]
  Api "trabajos/$($otro.id)/traducir" @{}
  Esperar 'y recoge otro si ya estaba abierta' 30 { (Sub) -eq 2 }
  Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`"" -Wait
  Start-Sleep 5
  [V]::SetForegroundWindow((Ventana).MainWindowHandle) | Out-Null
  1..4 | ForEach-Object { [Windows.Forms.SendKeys]::SendWait('{PGDN}'); Start-Sleep -Milliseconds 400 }
  Captura '8-boton-traducir'
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'se esconde otra vez' 15 { -not (Ventana) }
  Start-Process "$env:LOCALAPPDATA\Programs\Atomic Sub\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
  Esperar 'al quitar Atomic Sub deja de verla' 40 { -not (ConSub) }
  Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`"" -Wait
  Esperar 'abrirla otra vez saca la escondida' 15 { Ventana }
  if ((Procesos) -ne 1) { throw 'Hay dos copias' }
  Matar
  $n = [regex]::Match((Arranque), '^"(.+?)" (.+)$').Groups

  # --- arranque con Windows y version nueva (desde una lista de mentira)
  $falsa = New-Item -ItemType Directory -Force "$env:TEMP\falsa"
  Copy-Item $Instalador "$falsa\nuevo.exe"
  $suma = (Get-FileHash "$falsa\nuevo.exe" -Algorithm SHA256).Hash.ToLower()
  $json = ConvertTo-Json -Depth 5 @(@{ tag_name = 'pc-v99.0.1'; assets = @(@{ name = 'nuevo.exe'; digest = "sha256:$suma"; browser_download_url = 'http://127.0.0.1:9124/nuevo.exe' }) })
  [IO.File]::WriteAllText("$falsa\lista.json", $json)
  # no con el Python de la app: el instalador cierra todo lo de su carpeta
  $web2 = Start-Process python "-m http.server 9124 --bind 127.0.0.1 --directory `"$falsa`"" -PassThru -WindowStyle Hidden
  $env:ATOMIC_DOWNLOAD_VERSIONES = 'http://127.0.0.1:9124/lista.json'
  Start-Process $n[1].Value $n[2].Value
  Esperar 'arranca con Windows' 60 { Responde }
  Start-Sleep 8
  if (Ventana) { throw 'Al arrancar con Windows ensena la ventana' }
  Write-Host 'ok: arranca escondida'
  # abrirla justo mientras arranca escondida: tiene que salir esa misma, no otra copia
  Matar
  Start-Process $n[1].Value $n[2].Value
  for ($i = 0; $i -lt 600 -and -not (Responde); $i++) { Start-Sleep -Milliseconds 50 }
  $otra = Start-Process "$app\python\Atomic Download.exe" "-I `"$app\escritorio.py`"" -PassThru
  if (-not $otra.WaitForExit(40000)) { throw 'Abrirla mientras arranca abre otra copia' }
  Esperar 'sale al abrirla' 15 { Ventana }
  Start-Sleep 5; Captura '9-novedad'
  if ((Invoke-RestMethod http://127.0.0.1:8765/api/novedad).version -ne '99.0.1') { throw 'No ve la version nueva' }
  $b = Invoke-RestMethod http://127.0.0.1:8765/api/novedad/buscar -Method Post -ContentType application/json -Body '{}'
  if ($b.version -ne '99.0.1' -or -not $b.sola) { throw "Buscar actualizacion: $b" }
  Rename-Item "$falsa\lista.json" fuera.json
  $dicho = try { Api novedad/buscar @{}; 'nada' } catch { "$_" }
  Rename-Item "$falsa\fuera.json" lista.json
  if ($dicho -notlike '*No he podido mirarlo*') { throw "Sin poder buscar dice: $dicho" }
  Write-Host 'ok: el boton de buscar actualizacion'
  Api novedad @{}
  Esperar 'actualizar abre el instalador nuevo' 30 { Asistente }
  Start-Sleep 2; Intro
  Esperar 'el instalador cierra la app' 90 { (Procesos) -eq 0 }
  Start-Sleep 5
  Esperar 'acaba de actualizar' 200 { (Test-Path "$app\version.txt") -and (Asistente) -and -not (Get-ChildItem $app -Filter '*.tmp') }
  Start-Sleep 25; Captura '10-actualizada'
  Intro
  Esperar 'actualizada y abierta' 60 { Responde }
  Api ajustes @{ atajo = $false }
  Esperar 'sin atajo no arranca con Windows' 40 { -not (Arranque) }
  Api ajustes @{ atajo = $true }
  Esperar 'con atajo si' 40 { Arranque }

  # --- se actualiza sola. El instalador vacia static\: la marca desaparece cuando ha pasado
  $marca = "$app\static\marca.txt"
  $exe = "$app\python\Atomic Download.exe"; $con = "-I `"$app\escritorio.py`""
  function Instalando { @(Get-Process | Where-Object { $_.ProcessName -like 'Atomic-Download-Instalador*' }).Count -gt 0 }
  Remove-Item "$([Environment]::GetFolderPath('Desktop'))\Atomic Download.lnk"
  function Reabrir { Matar; Start-Process $exe $con; Esperar 'reabierta' 60 { Ventana } }
  function Listas { @(Select-String -Path "$datos\registro.txt" -Pattern '99.0.1 lista').Count }
  $n1 = Listas
  Reabrir
  Esperar 'baja sola la version nueva' 60 { (Listas) -gt $n1 }
  Set-Content $marca x
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'escondida, se actualiza sola' 120 { -not (Test-Path $marca) }
  Esperar 'y vuelve a su sitio' 90 { -not (Instalando) -and (Responde) }
  if (Ventana) { throw 'Al actualizarse sola ensena la ventana' }
  if (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Atomic Download.lnk") { throw 'Vuelve a poner el icono quitado' }
  Start-Process $exe $con -Wait
  Esperar 'se abre tras actualizarse' 20 { Ventana }
  $n1 = Listas
  Reabrir
  Esperar 'la tiene lista otra vez' 60 { (Listas) -gt $n1 }
  Api ajustes @{ atajo = $false }
  Set-Content $marca x
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'al cerrarla se actualiza sola' 60 { -not (Test-Path $marca) }
  Esperar 'acaba' 90 { -not (Instalando) }
  Start-Sleep 3
  if (Procesos) { throw 'Se ha vuelto a abrir sin pedirlo' }
  Set-Content $marca x
  Start-Process $exe $con
  Esperar 'arranca despues' 60 { Ventana }
  Start-Sleep 12
  (Ventana).CloseMainWindow() | Out-Null
  Esperar 'se cierra' 60 { (Procesos) -eq 0 }
  Start-Sleep 5
  if (-not (Test-Path $marca)) { throw 'Insiste con una version que no se deja instalar' }
  Write-Host 'ok: no insiste mas de dos veces'
  $env:ATOMIC_DOWNLOAD_VERSIONES = ''
  Stop-Process -Id $web.Id, $web2.Id -Force -ErrorAction SilentlyContinue
  Start-Process $exe $con
  Esperar 'arranca con la lista de verdad' 60 { Ventana }
  Api ajustes @{ atajo = $true }
  Esperar 'atajo puesto' 40 { Arranque }
  if (Select-String -Path "$datos\registro.txt" -Pattern 'sin retocar|Traceback|Sin aviso|otro programa' -Quiet) { throw 'Hay fallos en el registro' }

  Start-Process $Instalador '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
  if (-not (Test-Path "$app\python\Atomic Download.exe")) { throw 'Ha fallado instalar encima' }
  Write-Host 'ok: se instala encima con la app abierta'
} finally {
  if (Test-Path "$datos\registro.txt") { Write-Host '--- registro'; Get-Content "$datos\registro.txt" -Encoding utf8 }
}
Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES' -Wait
Esperar 'se desinstala' 60 { -not (Test-Path "$app\python") }
Esperar 'no deja restos en AppData' 30 { -not (Test-Path $datos) }
if (Arranque) { throw 'Al desinstalar sigue el arranque con Windows' }
Esperar 'quita los accesos directos' 30 { -not (Test-Path $menu) }
if (-not (Get-ChildItem $carpeta -Filter *.mp4)) { throw 'Ha borrado los videos' }
Write-Host 'TODO BIEN'
