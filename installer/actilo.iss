; Build with scripts/build_windows_installer.py. Only manager files are owned
; by this uninstaller; Skill/MCP integrations are maintained in the manager UI.
[Setup]
AppId={{B52D94AA-CB15-4BC1-BE81-8AD6A19A0C99}
AppName={#ProductName}
AppVerName={#ProductName} {#AppVersion}
SetupMutex=Actilo.Setup
AppVersion={#AppVersion}
AppPublisher=Jia001me
AppPublisherURL=https://github.com/Jia001me/Actilo
AppSupportURL=https://github.com/Jia001me/Actilo/issues
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
VersionInfoProductName={#ProductName}
VersionInfoDescription={#ProductName} Setup
VersionInfoOriginalFileName={#SetupBase}.exe
DefaultDirName={code:DefaultInstallDirectory}
UsePreviousAppDir=no
DefaultGroupName={#ProductName}
DisableDirPage=no
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename={#SetupBase}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=yes
UninstallDisplayIcon={app}\Actilo.exe
UninstallDisplayName={#ProductName} {#AppVersion}
CloseApplications=yes
RestartApplications=no
LicenseFile={#RepositoryRoot}\LICENSE.md
SetupLogging=yes
SetupIconFile={#RepositoryRoot}\installer\resources\actilo.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Messages]
english.SetupAppTitle=Actilo Setup
english.SetupWindowTitle=Actilo Setup
japanese.SetupAppTitle=Actilo セットアップ
japanese.SetupWindowTitle=Actilo セットアップ

[CustomMessages]
english.ActiloShortcut=Create a desktop shortcut
japanese.ActiloShortcut=デスクトップにショートカットを作成
english.ActiloUninstall=Uninstall Actilo
japanese.ActiloUninstall=Actilo のアンインストール
english.ActiloLaunch=Launch Actilo after installation
japanese.ActiloLaunch=インストール後に Actilo を起動
english.ActiloLegacyTitle=Major update available for Actilo v{#AppVersion}
japanese.ActiloLegacyTitle=Actilo v{#AppVersion} へのメジャーアップデート
english.ActiloLegacyBody=Versions below 1.7.0 require a manual installation. Download Actilo_{#AppVersion}_setup.exe from GitHub.
japanese.ActiloLegacyBody=1.7.0 より前のバージョンは手動で更新してください。GitHub から Actilo_{#AppVersion}_setup.exe をダウンロードします。
english.ActiloLegacyChoices=Choose Yes to open GitHub, or No to update later.
japanese.ActiloLegacyChoices=GitHub を開くには「はい」、後で更新するには「いいえ」を選択してください。
english.ActiloUpdate=Actilo Update
japanese.ActiloUpdate=Actilo の更新
english.ActiloPreflight=Backing up and checking the previous installation…
japanese.ActiloPreflight=以前のインストールをバックアップして確認しています…
english.ActiloPreflightFailed=The pre-installation check failed. Setup stopped and kept the original files and backup. See the installation log.
japanese.ActiloPreflightFailed=事前確認に失敗したためインストールを中止しました。元のファイルとバックアップは保持されています。インストールログを確認してください。
english.ActiloTransactionUnreadable=Setup stopped because it could not read the backup transaction.
japanese.ActiloTransactionUnreadable=バックアップの処理記録を読み取れなかったため、インストールを中止しました。
english.ActiloSync=Synchronizing and verifying the Skill, MCP, and Actilo…
japanese.ActiloSync=Skill、MCP、Actilo を同期して検証しています…
english.ActiloVerifyFailed=Actilo verification failed. Setup is restoring managed files and has kept the backup.
japanese.ActiloVerifyFailed=Actilo の検証に失敗しました。管理対象ファイルを復元しています。バックアップは保持されています。

[Tasks]
Name: "desktopicon"; Description: "{cm:ActiloShortcut}"

[Files]
#if FileExists(ExtractFileDir(PayloadPath) + "\Actilo.bundle.json")
Source: "{#ExtractFileDir(PayloadPath)}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#else
Source: "{#PayloadPath}"; DestDir: "{app}"; DestName: "Actilo.exe"; Flags: ignoreversion
#endif
Source: "{#RepositoryRoot}\LICENSE.md"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "{#RepositoryRoot}\installer\resources\third-party-licenses.txt"; DestDir: "{app}"; DestName: "THIRD-PARTY-LICENSES.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Actilo"; Filename: "{app}\Actilo.exe"
Name: "{group}\{cm:ActiloUninstall}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Actilo"; Filename: "{app}\Actilo.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Actilo.exe"; Description: "{cm:ActiloLaunch}"; Flags: nowait postinstall runasoriginaluser skipifsilent; Check: ShouldOfferLaunch

[Code]
function SetEnvironmentVariable(lpName, lpValue: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';
function CreateProbeFile(FileName: String; DesiredAccess, ShareMode: Cardinal;
  SecurityAttributes: Integer; CreationDisposition, FlagsAndAttributes: Cardinal;
  TemplateFile: THandle): THandle;
  external 'CreateFileW@kernel32.dll stdcall';
function CloseProbeFile(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

var
  ManagerUpdate: Boolean;
  LegacyInstallation: Boolean;
  PreviousDirectory: String;
  PreflightExecutable, TransactionPath: String;
  InstallationVerified: Boolean;

function ShouldOfferLaunch: Boolean;
begin
  Result := InstallationVerified and (not ManagerUpdate) and
    (ExpandConstant('{param:WMCPNOLAUNCH|0}') <> '1');
end;

function ShouldLaunchUpdate: Boolean;
begin
  Result := InstallationVerified and ManagerUpdate and
    (ExpandConstant('{param:WMCPNOLAUNCH|0}') <> '1');
end;

function IsLegacyVersion(Value: String): Boolean;
var
  Major, Minor, Dot: Integer;
begin
  { The local 1.2.919 build uses the current Actilo layout and update protocol. }
  if Value = '1.2.919' then
  begin
    Result := False;
    Exit;
  end;
  Dot := Pos('.', Value);
  Major := StrToIntDef(Copy(Value, 1, Dot - 1), 0);
  Delete(Value, 1, Dot);
  Dot := Pos('.', Value);
  if Dot = 0 then Dot := Length(Value) + 1;
  Minor := StrToIntDef(Copy(Value, 1, Dot - 1), 0);
  Result := (Major < 1) or ((Major = 1) and (Minor < 7));
end;

function InitializeSetup: Boolean;
var
  UninstallKey, PreviousVersion: String;
  BrowserCode: Integer;
begin
  { Also repairs launches from pre-1.8 managers whose environment refers to an
    extraction directory that disappears when the old manager exits. }
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  ManagerUpdate := ExpandConstant('{param:WMCPUPDATE|0}') = '1';
  Result := True;
  UninstallKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{B52D94AA-CB15-4BC1-BE81-8AD6A19A0C99}_is1';
  LegacyInstallation := RegQueryStringValue(HKCU64, UninstallKey, 'DisplayVersion', PreviousVersion) and IsLegacyVersion(PreviousVersion);
  if LegacyInstallation and (ManagerUpdate or WizardSilent) and
     (ExpandConstant('{param:ACTILOMANUALMIGRATION|0}') <> '1') then
  begin
    if MsgBox(CustomMessage('ActiloLegacyTitle') + #13#10 +
        CustomMessage('ActiloLegacyBody') + #13#10 +
        CustomMessage('ActiloLegacyChoices'), mbInformation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://github.com/Jia001me/Actilo/releases/latest', '', '', SW_SHOWNORMAL, ewNoWait, BrowserCode);
    Result := False;
    Exit;
  end;
  if LegacyInstallation then
    ManagerUpdate := False;
  { Older managers launch the new package without switches. An existing
    installation goes directly to its progress page; the first install keeps
    the normal location/license wizard. Avoid relaunching the active setup,
    which Windows can deny during initialization. }
  if (not WizardSilent) and
     RegQueryStringValue(HKCU64, UninstallKey, 'InstallLocation', PreviousDirectory) and
     (FileExists(AddBackslash(PreviousDirectory) + 'Actilo.exe') or
      FileExists(AddBackslash(PreviousDirectory) + 'Windows-MCP.exe')) and (not LegacyInstallation) then
    ManagerUpdate := True;
  if ManagerUpdate then
    Log('WMCP_UPDATE_MODE=progress-only');
end;

procedure InitializeWizard;
begin
  if ManagerUpdate then
  begin
    WizardForm.Caption := CustomMessage('ActiloUpdate');
    if PreviousDirectory <> '' then
      WizardForm.DirEdit.Text := RemoveBackslashUnlessRoot(PreviousDirectory);
  end;
end;

function DefaultInstallDirectory(Param: String): String;
var
  FreeBytes, TotalBytes: Int64;
  Probe, Candidate: String;
  Handle: THandle;
begin
  Result := ExpandConstant('{localappdata}\Programs\Actilo');
  if (PreviousDirectory <> '') and (not LegacyInstallation) then
  begin
    Result := RemoveBackslashUnlessRoot(PreviousDirectory);
    Exit;
  end;
  if DirExists('D:\') and GetSpaceOnDisk64('D:\', FreeBytes, TotalBytes) and
     (FreeBytes > 2147483648) then
  begin
    Candidate := 'D:\Actilo';
    if FileExists(Candidate) then Exit;
    try
      if DirExists(Candidate) then
        Probe := AddBackslash(Candidate)
      else
        Probe := 'D:\';
      Probe := Probe + '.actilo-probe-' + Copy(GetSHA256OfUnicodeString(ExpandConstant('{tmp}')), 1, 24) + '.tmp';
      { CREATE_NEW never touches an existing file; DELETE_ON_CLOSE removes our
        probe even if Setup is interrupted. Inno does not export GetTempFileName. }
      Handle := CreateProbeFile(Probe, $40000000, 0, 0, 1, $04000100, 0);
      if Handle <> -1 then
      begin
        CloseProbeFile(Handle);
        Result := Candidate;
      end;
    except
      Log('ACTILO_DEFAULT_DIR=local-appdata-fallback');
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Raw: AnsiString;
  ResultFile: String;
begin
  Result := '';
  if TransactionPath <> '' then
    Exit;
  try
    WizardForm.StatusLabel.Caption := CustomMessage('ActiloPreflight');
    ExtractTemporaryFiles('{app}\*');
    PreflightExecutable := ExpandConstant('{tmp}') + '\{app}\Actilo.exe';
    ResultFile := ExpandConstant('{tmp}\actilo-transaction.txt');
    if (not Exec(PreflightExecutable, '--installer-prepare="' + ExpandConstant('{app}') +
        '" --installer-result="' + ResultFile + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
    begin
      Log('ACTILO_PREFLIGHT_EXIT=' + IntToStr(Code));
      if LoadStringFromFile(ResultFile + '.error.json', Raw) then
        Log('ACTILO_PREFLIGHT_ERROR=' + UTF8Decode(Raw));
      Result := CustomMessage('ActiloPreflightFailed');
      Exit;
    end;
    if not LoadStringFromFile(ResultFile, Raw) then
    begin
      Result := CustomMessage('ActiloTransactionUnreadable');
      Exit;
    end;
    TransactionPath := Trim(UTF8Decode(Raw));
    Log('ACTILO_TRANSACTION=' + TransactionPath);
    Log('ACTILO_PREFLIGHT=PASS');
  except
    Result := GetExceptionMessage;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := CustomMessage('ActiloSync');
    if (TransactionPath = '') or (not Exec(PreflightExecutable,
        '--installer-commit="' + TransactionPath + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
      RaiseException(CustomMessage('ActiloVerifyFailed'));
    InstallationVerified := True;
    Log('WMCP_INSTALLED_INTEGRATIONS_SYNC=PASS');
    Log('ACTILO_INSTALL_VERIFIED=PASS');
  end;
  if (CurStep = ssDone) and ShouldLaunchUpdate then
  begin
    { Non-postinstall [Run] entries execute BEFORE ssPostInstall. Launching
      there raced the signed setup marker and opened a blocking recovery
      dialog. Commit already synchronized and verified every integration;
      start the ordinary manager once, only after successful verification. }
    Log('ACTILO_MANAGER_LAUNCH=after-verified-commit');
    if not ExecAsOriginalUser(ExpandConstant('{app}\Actilo.exe'), '', '',
        SW_SHOWNORMAL, ewNoWait, Code) then
      Log('ACTILO_MANAGER_LAUNCH_FAILED=' + IntToStr(Code));
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if not InstallationVerified then
  begin
    Log('ACTILO_INSTALL_VERIFIED=FAIL');
    Result := 8;
  end;
end;

procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if (TransactionPath <> '') and (not InstallationVerified) then
    if not Exec(PreflightExecutable, '--installer-rollback="' + TransactionPath + '"',
        '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      Log('ACTILO_RECOVERY_REQUIRED=' + TransactionPath);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { Silent mode already skips the interactive wizard internally. Skipping its
    initial/ready pages again prevents the engine from starting installation. }
  Result := ManagerUpdate and (not WizardSilent) and
    (PageID <> wpPreparing) and (PageID <> wpInstalling);
end;

procedure CurPageChanged(PageID: Integer);
begin
  if ManagerUpdate and (not WizardSilent) then
  begin
    WizardForm.BackButton.Visible := False;
    WizardForm.NextButton.Visible := False;
    { Inno always activates an initial/ready page even if ShouldSkipPage
      excludes it. Queue a normal click after the page transition finishes;
      a synchronous OnClick would be ignored while Inno is changing pages. }
    if (PageID <> wpPreparing) and (PageID <> wpInstalling) then
      PostMessage(WizardForm.NextButton.Handle, $00F5, 0, 0);
  end;
end;
