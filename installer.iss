; ============================================================
; 个人账本管理系统 - Inno Setup 安装脚本
; 版本: 24.0.0（与 config.py 的 APP_VERSION 保持一致）
; 适配: PyInstaller onedir 模式（默认）
;
; 使用流程：
;   1. 用 PyInstaller 打包成 onedir 目录：
;      pyinstaller --noconfirm --clean 账本管理系统.spec
;   2. 确认 dist\账本管理系统\ 目录下存在 账本管理系统.exe
;   3. 用 Inno Setup Compiler 打开本脚本，点击 Compile
;   4. 生成的安装包在 Output\ 目录
;
; 若改用 onefile 模式，请看 [Files] 段注释中的切换说明
;
; ★ 修复 1：不再无条件删除 {app}\backup，改为与数据目录一起
;           询问用户是否保留（防止误删用户多年备份）。
; ★ 修复 2：#define MyAppId 使用双花括号结尾，符合官方规范，
;           同时保持 [Code] 中 GetUninstallString 兼容。
; ============================================================

#define MyAppName        "个人账本管理系统"
#define MyAppVersion     "24.0.0"
#define MyAppPublisher   "renjiangcheng"
#define MyAppURL         "https://example.com"
#define MyAppExeName     "账本管理系统.exe"
#define MyAppDirName     "账本管理系统"
#define MyDataDirName    "账本管理系统数据"
#define MyBuildDir       "dist\账本管理系统"
; ★ 修复 2：双花括号开头 + 双花括号结尾
#define MyAppId          "{{8B3D9D72-6B5A-4A2C-9F3E-2A6E1D8C4F7B}}"

[Setup]
; ---------- 基本信息 ----------
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
AppCopyright=Copyright © 2026 {#MyAppPublisher}

; ---------- 版本信息（用于 exe 资源属性） ----------
VersionInfoVersion=24.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} 安装程序
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright=Copyright © 2026 {#MyAppPublisher}

; ---------- 安装目录 / 权限 ----------
; 用户级安装（不需要管理员权限，数据目录默认可写）
; 若想全机器安装（装到 Program Files），改为 PrivilegesRequired=admin
DefaultDirName={autopf}\{#MyAppDirName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

; ---------- 安装向导外观 ----------
WizardStyle=modern
WizardSizePercent=110
DisableWelcomePage=no
DisableFinishedPage=no
ShowLanguageDialog=auto

; ---------- 输出文件 ----------
OutputDir=Output
OutputBaseFilename={#MyAppName}_Setup_{#MyAppVersion}
SetupIconFile=tb\npg.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

; ---------- 压缩 ----------
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes

; ---------- 系统要求 ----------
; MinVersion=10.0 → 仅支持 Win10+
; 若需要支持 Win7 SP1，改成 6.1sp1
MinVersion=10.0
; 若你的 PyInstaller 打的是 32 位 exe，把这两行改成 x86compatible
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; ---------- 其他 ----------
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
ChangesAssociations=no
DisableDirPage=no
DisableReadyPage=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon";      Description: "创建桌面快捷方式";       GroupDescription: "附加任务:"; Flags: checkedonce
Name: "quicklaunchicon";  Description: "创建快速启动栏图标";     GroupDescription: "附加任务:"; Flags: unchecked

[Files]
; ============================================================
; 主程序（onedir 模式）
; ============================================================
; 1) 主 exe
Source: "{#MyBuildDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; 2) PyInstaller 产出的所有依赖（_internal 等子目录 + dll）
;    排除 exe 本身、排除用户数据目录、排除可能存在的备份/照片目录
Source: "{#MyBuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "{#MyAppExeName},{#MyDataDirName}\*,backup\*,photos\*"

; ============================================================
; 若改用 onefile 模式（dist\账本管理系统.exe 单文件）：
;   请注释掉上面两行 Source，替换为下面一行：
; ------------------------------------------------------------
; Source: "{#MyBuildDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; ============================================================

; ---------- 图标资源（保证 app_path\tb\ 下存在） ----------
Source: "tb\npg.ico"; DestDir: "{app}\tb"; Flags: ignoreversion
Source: "tb\npg.png"; DestDir: "{app}\tb"; Flags: ignoreversion

; ---------- 可选：说明文档 ----------
; Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
; 开始菜单
Name: "{group}\{#MyAppName}";            Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "个人财务记账工具"
Name: "{group}\卸载 {#MyAppName}";       Filename: "{uninstallexe}";        Comment: "卸载 {#MyAppName}"
; 桌面
Name: "{autodesktop}\{#MyAppName}";      Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
; 快速启动栏（旧系统）
Name: "{userappdata}\Microsoft\Internet Explorer\Quick Launch\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: quicklaunchicon

[Run]
; 安装完成后启动
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; ★ 修复 1：已移除 {app}\backup —— 备份与用户数据同等重要，
;            改为在 CurUninstallStepChanged 中由用户决定是否删除。
;            仅清理构建缓存。
Type: filesandordirs; Name: "{app}\__pycache__"

[Code]
// ============================================================
// ★ 修复 1：卸载时询问是否保留用户数据 + 备份目录
// ============================================================
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  BackupDir: String;
  UserAnswer: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{app}\{#MyDataDirName}');
    BackupDir := ExpandConstant('{app}\backup');

    // 数据目录 & 备份目录至少存在一个才询问
    if DirExists(DataDir) or DirExists(BackupDir) then
    begin
      UserAnswer := MsgBox(
        '是否保留您的账本数据和备份？' + #13#10 + #13#10 +
        '数据目录：' + DataDir + #13#10 +
        '备份目录：' + BackupDir + #13#10 + #13#10 +
        '【是】保留数据（推荐，日后重装可直接恢复）' + #13#10 +
        '【否】彻底删除所有数据（不可撤销！）',
        mbConfirmation, MB_YESNO);
      if UserAnswer = IDNO then
      begin
        if DirExists(DataDir) then
          DelTree(DataDir, True, True, True);
        if DirExists(BackupDir) then
          DelTree(BackupDir, True, True, True);
      end;
    end;
  end;
end;

// ============================================================
// 旧版本检测 & 静默卸载
// ============================================================
function GetUninstallString(): String;
var
  sUnInstPath: String;
  sUnInstallString: String;
begin
  // ★ 修复 2：MyAppId 已使用 "{{GUID}}" 格式，
  //           ExpandConstant 处理 {{ / }} 转义后得到单花括号 GUID，
  //           与 Inno Setup 注册表键完全一致。
  sUnInstPath := ExpandConstant(
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#MyAppId}_is1');
  sUnInstallString := '';
  if not RegQueryStringValue(HKLM, sUnInstPath,
                             'UninstallString', sUnInstallString) then
    RegQueryStringValue(HKCU, sUnInstPath,
                        'UninstallString', sUnInstallString);
  Result := sUnInstallString;
end;

function IsUpgrade(): Boolean;
begin
  Result := (GetUninstallString() <> '');
end;

function UnInstallOldVersion(): Integer;
var
  sUnInstallString: String;
  iResultCode: Integer;
begin
  Result := 0;
  sUnInstallString := GetUninstallString();
  if sUnInstallString <> '' then
  begin
    sUnInstallString := RemoveQuotes(sUnInstallString);
    if Exec(sUnInstallString, '/SILENT /NORESTART /SUPPRESSMSGBOXES',
            '', SW_HIDE, ewWaitUntilTerminated, iResultCode) then
      Result := 3
    else
      Result := 2;
  end
  else
    Result := 1;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if IsUpgrade() then
    begin
      UnInstallOldVersion();
    end;
  end;
end;

// ============================================================
// 安装前检查：磁盘空间（保守给出 200MB 阈值）
// ============================================================
function InitializeSetup(): Boolean;
var
  FreeMB, TotalMB: Cardinal;
  InstallDir: String;
begin
  Result := True;
  InstallDir := ExpandConstant('{autopf}');
  if GetSpaceOnDisk(InstallDir, True, FreeMB, TotalMB) then
  begin
    if FreeMB < 200 then
    begin
      if MsgBox('安装盘可用空间不足 200MB，是否仍要继续？',
                mbConfirmation, MB_YESNO) = IDNO then
        Result := False;
    end;
  end;
end;

