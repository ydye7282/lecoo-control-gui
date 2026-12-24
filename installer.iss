#define MyAppName "Lecoo Control Center"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "ydye7282"
#define MyAppExeName "LecooControlCenter.exe"

; 卸载时清理当前用户自启注册表项及历史旧版（v1.0/v1.1）遗留计划任务（刻意保留底层服务 LecooControlDaemon）
#define TaskLaunch "LecooControlCenter_Launch"
#define TaskAutoStart "LecooControlCenter_AutoStart"
#define TaskLegacy "LecooControlCenter"
#define RunRegPath "Software\Microsoft\Windows\CurrentVersion\Run"
#define RunValueName "LecooControlCenter"
#define AppSettingsRegPath "Software\LecooControlGUI"

[Setup]
AppId={{8D6B4F12-6D1C-4B8E-9A14-9F2C6B5A31E7}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; 避免与官方底层内核目录 Program Files\LecooControlCenter 重名冲突
DefaultDirName={autopf}\LecooControlCenterGUI
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousPrivileges=yes
OutputDir=release
OutputBaseFilename=LCC-GUI-v{#MyAppVersion}-Windows-Setup
SetupIconFile=assets\icons\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ShowLanguageDialog=auto
UsePreviousAppDir=yes
UsePreviousGroup=yes
DisableDirPage=auto
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
english.ScopeCurrentUser=Current User
english.ScopeAllUsers=All Users (Administrator)
english.CrossScopePrompt=Detected an existing "%1" installation%2.%nContinuing directly may create duplicate entries in Installed Apps.%nUninstall the existing version first and continue?
english.CrossScopeUninstallFailed=Failed to uninstall the previous version (it may have been canceled or lacked permissions).%nPlease uninstall it manually from "Installed Apps" and run setup again.
english.SameScopeUpgradePrompt=Detected an existing installation (v%1).%nContinue to upgrade in place?
english.SameScopeUpgradePromptNoVer=Detected an existing installation.%nContinue to upgrade in place?
english.RemoveUserSettingsPrompt=Do you also want to remove saved user preferences (registry settings)?

chinesesimplified.ScopeCurrentUser=当前用户
chinesesimplified.ScopeAllUsers=所有用户（管理员）
chinesesimplified.CrossScopePrompt=检测到系统已以“%1”模式安装了本软件%2。%n直接安装会产生两份重复记录，是否先卸载旧版本再继续安装？
chinesesimplified.CrossScopeUninstallFailed=旧版本未能完成卸载（可能被取消或权限不足），本次安装已中止。%n请先在系统“已安装的应用”中手动卸载旧版本后再重试。
chinesesimplified.SameScopeUpgradePrompt=检测到已安装版本 v%1，是否直接覆盖升级？
chinesesimplified.SameScopeUpgradePromptNoVer=检测到已安装旧版本，是否直接覆盖升级？
chinesesimplified.RemoveUserSettingsPrompt=是否同时清除本软件保存的用户偏好配置？

russian.ScopeCurrentUser=Текущий пользователь
russian.ScopeAllUsers=Все пользователи (Администратор)
russian.CrossScopePrompt=Обнаружена существующая установка (%1)%2.%nПрямая установка может создать дубликат в списке приложений.%nУдалить предыдущую версию и продолжить установку?
russian.CrossScopeUninstallFailed=Не удалось удалить предыдущую версию (отменено или недостаточно прав).%nУдалите её вручную через «Установленные приложения» и повторите попытку.
russian.SameScopeUpgradePrompt=Обнаружена установленная версия v%1.%nОбновить поверх текущей установки?
russian.SameScopeUpgradePromptNoVer=Обнаружена установленная версия.%nОбновить поверх текущей установки?
russian.RemoveUserSettingsPrompt=Удалить также сохранённые пользовательские настройки?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\LecooControlCenter\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
function IsAppRunning(): Boolean;
var
  CmdParams: string;
  ResultCode: Integer;
begin
  CmdParams := '/C tasklist /FO CSV /NH /FI "IMAGENAME eq {#MyAppExeName}" | find /I "{#MyAppExeName}" >nul';
  Result := Exec(ExpandConstant('{cmd}'), CmdParams, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

procedure StopRunningApp();
var
  TaskKillPath: string;
  ResultCode, ErrorCode: Integer;
begin
  if not IsAppRunning() then
    Exit;

  TaskKillPath := ExpandConstant('{sys}\taskkill.exe');

  // 1. 先尝试温和关闭
  Exec(TaskKillPath, '/IM "{#MyAppExeName}"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);

  // 2. 若仍驻留，尝试普通权限强制结束
  if IsAppRunning() then
  begin
    Exec(TaskKillPath, '/F /T /IM "{#MyAppExeName}"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(500);
  end;

  // 3. 若程序是以免 UAC 管理员态运行的，且当前安装/卸载器无管理员权限，则按需提权结束进程
  if IsAppRunning() and (not IsAdmin) then
  begin
    ShellExec('runas', TaskKillPath, '/F /T /IM "{#MyAppExeName}"', '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
    Sleep(500);
  end;
end;

function ScheduledTaskExists(const TaskName: string): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\schtasks.exe'), '/Query /TN "' + TaskName + '"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

procedure CleanupScheduledTasks();
var
  CmdParams: string;
  ResultCode, ErrorCode: Integer;
begin
  // 没部署过免 UAC / 自启任务的用户直接跳过，避免无意义的 UAC 弹窗
  if not (ScheduledTaskExists('{#TaskLaunch}') or
          ScheduledTaskExists('{#TaskAutoStart}') or
          ScheduledTaskExists('{#TaskLegacy}')) then
    Exit;

  CmdParams := '/C schtasks /Delete /TN "{#TaskLaunch}" /F & ' +
               'schtasks /Delete /TN "{#TaskAutoStart}" /F & ' +
               'schtasks /Delete /TN "{#TaskLegacy}" /F';

  if IsAdmin then
    Exec(ExpandConstant('{cmd}'), CmdParams, '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
  else
    ShellExec('runas', ExpandConstant('{cmd}'), CmdParams, '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
end;

procedure DeleteDesktopShortcutsInDir(const Dir: string);
begin
  DeleteFile(AddBackslash(Dir) + 'Lecoo Control Center.lnk');
  DeleteFile(AddBackslash(Dir) + 'Lecoo Control Center (免UAC).lnk');
  DeleteFile(AddBackslash(Dir) + 'Lecoo Control Center (Admin).lnk');
end;

procedure CleanupAutostartRunEntry();
begin
  if RegValueExists(HKCU, '{#RunRegPath}', '{#RunValueName}') then
    RegDeleteValue(HKCU, '{#RunRegPath}', '{#RunValueName}');
end;

procedure CleanupDesktopShortcuts();
begin
  DeleteDesktopShortcutsInDir(ExpandConstant('{userdesktop}'));
  if IsAdmin then
    DeleteDesktopShortcutsInDir(ExpandConstant('{commondesktop}'));
end;

procedure CleanupUserSettings();
begin
  // 跨权限升级触发的静默卸载不删配置，确保用户设置无感保留
  if UninstallSilent then
    Exit;

  if RegKeyExists(HKCU, '{#AppSettingsRegPath}') then
  begin
    if SuppressibleMsgBox(CustomMessage('RemoveUserSettingsPrompt'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      RegDeleteKeyIncludingSubkeys(HKCU, '{#AppSettingsRegPath}');
  end;
end;

function GetUninstallInfo(const RootKey: Integer; const SubKey: string; var UninstStr, Ver: string): Boolean;
begin
  UninstStr := '';
  Ver := '';
  Result := RegQueryStringValue(RootKey, SubKey, 'UninstallString', UninstStr) and (UninstStr <> '');
  if Result then
    RegQueryStringValue(RootKey, SubKey, 'DisplayVersion', Ver);
end;

function RunUninstaller(const UninstStr: string): Boolean;
var
  UninstPath: string;
  ErrorCode: Integer;
begin
  UninstPath := RemoveQuotes(UninstStr);
  Result := ShellExec('', UninstPath, '/SILENT /NORESTART /SUPPRESSMSGBOXES', '', SW_SHOWNORMAL, ewWaitUntilTerminated, ErrorCode);
end;

function InitializeSetup(): Boolean;
var
  UninstallKey: string;
  CurrentRoot, OppositeRoot: Integer;
  OppositeScopeName: string;
  UninstStr, InstalledVer, VerText, Msg: string;
begin
  Result := True;
  UninstallKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' +
    ExpandConstant('{#emit SetupSetting("AppId")}') + '_is1';

  if IsAdminInstallMode then
  begin
    CurrentRoot := HKLM;
    OppositeRoot := HKCU;
    OppositeScopeName := CustomMessage('ScopeCurrentUser');
  end
  else
  begin
    CurrentRoot := HKCU;
    OppositeRoot := HKLM;
    OppositeScopeName := CustomMessage('ScopeAllUsers');
  end;

  // 1. 检测到跨权限旧版：先停进程并静默卸载旧版，避免“已安装的应用”出现两条记录
  if GetUninstallInfo(OppositeRoot, UninstallKey, UninstStr, InstalledVer) then
  begin
    if InstalledVer <> '' then
      VerText := ' (v' + InstalledVer + ')'
    else
      VerText := '';

    Msg := FmtMessage(CustomMessage('CrossScopePrompt'), [OppositeScopeName, VerText]);
    if SuppressibleMsgBox(Msg, mbConfirmation, MB_YESNO, IDYES) <> IDYES then
    begin
      Result := False;
      Exit;
    end;

    StopRunningApp();
    if (not RunUninstaller(UninstStr)) or RegKeyExists(OppositeRoot, UninstallKey) then
    begin
      SuppressibleMsgBox(CustomMessage('CrossScopeUninstallFailed'), mbError, MB_OK, IDOK);
      Result := False;
      Exit;
    end;
  end;

  // 2. 检测到同权限旧版：原位覆盖升级确认
  if GetUninstallInfo(CurrentRoot, UninstallKey, UninstStr, InstalledVer) then
  begin
    if InstalledVer <> '' then
      Msg := FmtMessage(CustomMessage('SameScopeUpgradePrompt'), [InstalledVer])
    else
      Msg := CustomMessage('SameScopeUpgradePromptNoVer');

    Result := SuppressibleMsgBox(Msg, mbConfirmation, MB_YESNO, IDYES) = IDYES;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): string;
begin
  StopRunningApp();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    StopRunningApp();
    CleanupAutostartRunEntry();
    CleanupScheduledTasks();
    CleanupDesktopShortcuts();
    CleanupUserSettings();
  end;
end;