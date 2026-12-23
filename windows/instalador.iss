; Instalador de Windows (Inno Setup). Lo compila .github/workflows/windows.yml
#ifndef Version
  #define Version "1.9"
#endif

[Setup]
AppId={{6E0B5C1D-3C0F-4B7E-9A57-2D1F0A7C8E41}
AppName=Atomic Download
AppVersion={#Version}
AppPublisher=Atomic Download
DefaultDirName={autopf}\Atomic Download
DisableProgramGroupPage=yes
DisableDirPage=yes
WizardResizable=no
; Solo para tu usuario: no pide permisos de administrador
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\salida
OutputBaseFilename=Atomic-Download-Instalador-{#Version}
SetupIconFile=icono.ico
UninstallDisplayIcon={app}\icono.ico
UninstallDisplayName=Atomic Download
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[InstallDelete]
; al actualizar, nada de restos de la versión anterior
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\static"
Type: filesandordirs; Name: "{app}\complementos"

[Files]
; pantallas del instalador (arte/generar.js), para cada escala de Windows
Source: "..\arte-bmp\*.bmp"; Flags: dontcopy
Source: "..\static\fonts\JetBrainsMono.ttf"; Flags: dontcopy
Source: "..\paquete\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Atomic Download"; Filename: "{app}\python\Atomic Download.exe"; Parameters: "-I ""{app}\escritorio.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icono.ico"; AppUserModelID: "AtomicDownload.App"
Name: "{autodesktop}\Atomic Download"; Filename: "{app}\python\Atomic Download.exe"; Parameters: "-I ""{app}\escritorio.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icono.ico"; AppUserModelID: "AtomicDownload.App"; Check: QuiereIcono

[Registry]
; el arranque con Windows lo pone la app si activas el atajo; aquí solo se borra al desinstalar
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Atomic Download"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\python\Atomic Download.exe"; Parameters: "-I ""{app}\escritorio.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Atomic Download}"; Flags: nowait postinstall skipifsilent
; actualización sola con la app en segundo plano: vuelve a dejarla junto al reloj
Filename: "{app}\python\Atomic Download.exe"; Parameters: "-I ""{app}\escritorio.py"" --fondo"; WorkingDir: "{app}"; Flags: nowait; Check: Reabrir

[UninstallDelete]
; los vídeos y el historial se quedan
Type: filesandordirs; Name: "{app}"
Type: filesandordirs; Name: "{localappdata}\Atomic Download"

[Code]

const
  Tinta = $EDEDED;
  Fondo = $000000;

var
  Capa: TPanel;
  Imagen, Boton, Boton2, Marca: TBitmapImage;
  Relleno, Cursor: TPanel;
  Porcentaje: TNewStaticText;
  ConIcono: Boolean;
  Ppp: Integer;
  Escala: String;

function GetDC(h: HWND): LongWord; external 'GetDC@user32.dll stdcall';
function ReleaseDC(h: HWND; dc: LongWord): Integer; external 'ReleaseDC@user32.dll stdcall';
function GetDeviceCaps(dc: LongWord; i: Integer): Integer; external 'GetDeviceCaps@gdi32.dll stdcall';
function GetSystemMetrics(i: Integer): Integer; external 'GetSystemMetrics@user32.dll stdcall';
function AddFontResourceEx(f: String; fl, r: LongWord): Integer; external 'AddFontResourceExW@gdi32.dll stdcall';
function SetTimer(h: HWND; id, ms, fn: LongWord): LongWord; external 'SetTimer@user32.dll stdcall';
function KillTimer(h: HWND; id: LongWord): Boolean; external 'KillTimer@user32.dll stdcall';
function DwmSetWindowAttribute(h: HWND; a: LongWord; var v: Integer; t: LongWord): Integer;
  external 'DwmSetWindowAttribute@dwmapi.dll stdcall delayload';

function QuiereIcono(): Boolean;
begin
  Result := ConIcono;
  { al actualizarse sola no vuelve a poner un icono que hayas quitado }
  if ExpandConstant('{param:ACTUALIZAR|0}') = '1' then
    Result := FileExists(ExpandConstant('{autodesktop}\Atomic Download.lnk'));
end;

function Reabrir(): Boolean;
begin
  Result := ExpandConstant('{param:REABRIR|0}') = '1';
end;

{ medidas de arte/generar.js, pasadas a la escala de esta pantalla }
function E(n: Integer): Integer;
begin
  Result := (n * Ppp + 48) div 96;
end;

procedure Poner(b: TBitmapImage; Nombre: String);
var
  f: String;
begin
  f := Nombre + '-' + Escala + '.bmp';
  if not FileExists(ExpandConstant('{tmp}\') + f) then ExtractTemporaryFile(f);
  b.Bitmap.LoadFromFile(ExpandConstant('{tmp}\') + f);
end;

function Nueva(x, y, an, al: Integer): TBitmapImage;
begin
  Result := TBitmapImage.Create(WizardForm);
  Result.Parent := Capa;
  Result.Stretch := True;
  Result.SetBounds(E(x), E(y), E(an), E(al));
end;

function NuevoPanel(x, y, an, al: Integer): TPanel;
begin
  Result := TPanel.Create(WizardForm);
  Result.Parent := Capa;
  Result.BevelOuter := bvNone;
  Result.ParentBackground := False;
  Result.Color := Tinta;
  Result.SetBounds(E(x), E(y), E(an), E(al));
end;

procedure Seguir(Sender: TObject);
begin
  WizardForm.NextButton.OnClick(WizardForm.NextButton);
end;

procedure SoloCerrar(Sender: TObject);
begin
  if WizardForm.RunList.Items.Count > 0 then WizardForm.RunList.Checked[0] := False;
  Seguir(Sender);
end;

procedure CambiarMarca(Sender: TObject);
begin
  ConIcono := not ConIcono;
  if ConIcono then Poner(Marca, 'marca-si') else Poner(Marca, 'marca-no');
end;

procedure Parpadeo(h, m, id, t: LongWord);
begin
  Cursor.Visible := not Cursor.Visible;
end;

procedure InitializeWizard();
var
  dc: LongWord;
  v: Integer;
begin
  ConIcono := True;
  dc := GetDC(0);
  Ppp := GetDeviceCaps(dc, 88);
  ReleaseDC(0, dc);
  if Ppp <= 96 then Escala := '100' else if Ppp <= 120 then Escala := '125'
  else if Ppp <= 144 then Escala := '150' else Escala := '200';

  ExtractTemporaryFile('JetBrainsMono.ttf');
  AddFontResourceEx(ExpandConstant('{tmp}\JetBrainsMono.ttf'), $10, 0);

  WizardForm.ClientWidth := E(720);
  WizardForm.ClientHeight := E(460);
  WizardForm.Left := (GetSystemMetrics(0) - WizardForm.Width) div 2;
  WizardForm.Top := (GetSystemMetrics(1) - WizardForm.Height) div 2;
  WizardForm.Color := Fondo;
  try  { barra de título oscura (Windows 10) y negra (Windows 11) }
    v := 1;
    DwmSetWindowAttribute(WizardForm.Handle, 20, v, 4);
    v := Fondo;
    DwmSetWindowAttribute(WizardForm.Handle, 35, v, 4);
  except
  end;

  { La capa tapa el asistente de siempre, que sigue debajo haciendo el trabajo (y atendiendo a Intro y Esc) }
  Capa := TPanel.Create(WizardForm);
  Capa.Parent := WizardForm;
  Capa.BevelOuter := bvNone;
  Capa.ParentBackground := False;
  Capa.Color := Fondo;
  Capa.SetBounds(0, 0, E(720), E(460));

  Imagen := Nueva(0, 0, 720, 460);
  Boton := Nueva(60, 314, 200, 52);
  Boton.Cursor := crHand;
  Boton.OnClick := @Seguir;
  Boton2 := Nueva(276, 314, 140, 52);
  Boton2.Cursor := crHand;
  Boton2.OnClick := @SoloCerrar;
  Marca := Nueva(284, 314, 280, 52);
  Marca.Cursor := crHand;
  Marca.OnClick := @CambiarMarca;
  Relleno := NuevoPanel(64, 376, 0, 16);
  Cursor := NuevoPanel(0, 106, 50, 100);

  Porcentaje := TNewStaticText.Create(WizardForm);
  Porcentaje.Parent := Capa;
  Porcentaje.AutoSize := False;
  Porcentaje.SetBounds(E(60), E(292), E(200), E(60));
  Porcentaje.Color := Fondo;
  Porcentaje.Font.Name := 'JetBrains Mono';
  Porcentaje.Font.Height := -E(46);
  Porcentaje.Font.Style := [fsBold];
  Porcentaje.Font.Color := Tinta;
  Porcentaje.Caption := '0%';

  SetTimer(WizardForm.Handle, 47, 600, CreateCallback(@Parpadeo));
end;

procedure CurPageChanged(Pagina: Integer);
begin
  { cualquier otra página (un error, por ejemplo) sale con el aspecto de siempre }
  Capa.Visible := (Pagina = wpReady) or (Pagina = wpInstalling) or (Pagina = wpFinished);
  if not Capa.Visible then Exit;
  Boton.Visible := Pagina <> wpInstalling;
  Boton2.Visible := Pagina = wpFinished;
  Marca.Visible := Pagina = wpReady;
  Relleno.Visible := Pagina = wpInstalling;
  Porcentaje.Visible := Pagina = wpInstalling;
  if Pagina = wpReady then begin
    Poner(Imagen, 'inicio');
    Poner(Boton, 'b-instalar');
    if ConIcono then Poner(Marca, 'marca-si') else Poner(Marca, 'marca-no');
    Cursor.Left := E(60 + 396 + 10);
  end else if Pagina = wpInstalling then begin
    Poner(Imagen, 'instalando');
    Cursor.Left := E(60 + 553 + 10);
  end else begin
    Poner(Imagen, 'listo');
    Poner(Boton, 'b-abrir');
    Poner(Boton2, 'b-cerrar');
    Cursor.Left := E(60 + 291 + 10);
  end;
  Capa.BringToFront;
end;

procedure CurInstallProgressChanged(Van, Total: Integer);
var
  p: Integer;
begin
  if Total <= 0 then Exit;
  p := Round(100.0 * Van / Total);
  Relleno.Width := E(592 * p div 100);
  if Porcentaje.Caption <> IntToStr(p) + '%' then Porcentaje.Caption := IntToStr(p) + '%';
end;

procedure DeinitializeSetup();
begin
  if Capa <> nil then KillTimer(WizardForm.Handle, 47);
end;
{ Cierra la app si está abierta: solo los procesos de esta carpeta y su ventana, no otros Python ni tu navegador }
procedure CerrarApp();
var
  Codigo: Integer;
  Orden: String;
begin
  Orden := 'Get-CimInstance Win32_Process | Where-Object { ($_.ExecutablePath -like ''' + ExpandConstant('{app}') +
    '\*'') -or ($_.CommandLine -like ''*--user-data-dir=*' + ExpandConstant('{localappdata}') +
    '\Atomic Download\ventana*'') } | Where-Object { $_.Name -ne ''powershell.exe'' -and $_.Name -notlike ''unins*'' } | ' +
    'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }';
  Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "' + Orden + '"', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
  Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CerrarApp();
  Result := '';
end;

procedure CurUninstallStepChanged(Paso: TUninstallStep);
begin
  if Paso = usUninstall then CerrarApp();
end;
