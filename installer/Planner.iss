[Setup]
AppId=skyline.Planner.Desktop
AppName=Планер
AppVersion={#PlannerVersion}
AppPublisher=skyline
AppPublisherURL=https://github.com/sskkyylliinnee/task-manager-python
AppSupportURL=https://github.com/sskkyylliinnee/task-manager-python/issues
VersionInfoVersion={#PlannerVersion}.0.0
DefaultDirName={localappdata}\Programs\Planner
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=planner.ico
UninstallDisplayIcon={app}\Planner.exe
OutputDir=..\dist
OutputBaseFilename=PlannerSetup
Compression=none
UsePreviousTasks=no
RestartApplications=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "autostart"; Description: "Запускать Планер вместе с Windows"; Flags: unchecked
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked

[Files]
Source: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "..\dist\Planner.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Планер"; Filename: "{app}\Planner.exe"
Name: "{userdesktop}\Планер"; Filename: "{app}\Planner.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Planner.Tasks.Desktop"; ValueData: """{app}\Planner.exe"""; Tasks: autostart

[Run]
Filename: "{app}\Planner.exe"; Description: "Запустить Планер после установки"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\.Planner.exe.previous"

[Code]
const
  RuntimeKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunName = 'Planner.Tasks.Desktop';

var
  RuntimePage: TOutputMarqueeProgressWizardPage;

function RuntimeInstalled(Root: Integer): Boolean;
var
  Version: String;
  Parsed: Int64;
begin
  Result := RegQueryStringValue(Root, RuntimeKey, 'pv', Version) and
    StrToVersion(Version, Parsed) and (Parsed > 0);
end;

function HasWebView2: Boolean;
begin
  Result := RuntimeInstalled(HKLM32) or RuntimeInstalled(HKCU32) or RuntimeInstalled(HKCU64);
end;

procedure InitializeWizard;
var
  Current: String;
begin
  RuntimePage := CreateOutputMarqueeProgressPage(
    'Установка Microsoft Edge WebView2', 'Компонент нужен для отображения окна Планера.');
  if not WizardSilent and RegQueryStringValue(HKCU, RunKey, RunName, Current) and
     (Current <> '') then
    WizardSelectTasks('autostart');
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + NewLine + MemoTasksInfo;
  if not HasWebView2 then
    Result := Result + NewLine + NewLine +
      'Потребуется интернет. Загрузчик Microsoft скачает и установит WebView2 Runtime.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Bootstrapper: String;
  Code: Integer;
begin
  Result := '';
  if HasWebView2 then begin
    Log('WebView2 already installed');
    Exit;
  end;

  RuntimePage.SetText('Загружаем и устанавливаем WebView2 с серверов Microsoft…', '');
  RuntimePage.Show;
  try
    RuntimePage.Animate;
    Bootstrapper := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
    if not FileExists(Bootstrapper) then
      ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
    if CompareText(GetSHA256OfFile(Bootstrapper), '{#BootstrapperHash}') <> 0 then begin
      Result := 'Загрузчик WebView2 повреждён. Скачайте PlannerSetup.exe заново.';
      Exit;
    end;
    Log('Starting Microsoft WebView2 bootstrapper');
    if not Exec(Bootstrapper, '/silent /install', ExpandConstant('{tmp}'),
                SW_HIDE, ewWaitUntilTerminated, Code) then begin
      Result := 'Не удалось запустить загрузчик WebView2. ' + SysErrorMessage(Code);
      Exit;
    end;
    Log(Format('WebView2 bootstrapper exit code %d', [Code]));
    if not HasWebView2 then begin
      NeedsRestart := Code = 3010;
      if NeedsRestart then
        Result := 'Для завершения установки WebView2 перезагрузите компьютер.'
      else
        Result := 'Не удалось установить WebView2. Проверьте подключение к интернету ' +
          'и повторите установку. Код ' + IntToStr(Code) + '.';
    end;
  finally
    RuntimePage.Hide;
  end;
end;

procedure RemoveStartupForThisCopy;
var
  Current: String;
begin
  if RegQueryStringValue(HKCU, RunKey, RunName, Current) and
     (CompareText(Current, ExpandConstant('"{app}\Planner.exe"')) = 0) then
    RegDeleteValue(HKCU, RunKey, RunName);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not WizardIsTaskSelected('autostart') then
    RemoveStartupForThisCopy;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RemoveStartupForThisCopy;
end;
