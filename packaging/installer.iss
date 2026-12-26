; Wayread installer. Build the program first (packaging\build_exe.bat), then:
;     ISCC.exe packaging\installer.iss
; Result: dist\Wayread-Setup-<version>.exe
;
; Inside: the program, a private Java 21 (packaging\third_party\jre) and veraPDF (packaging\third_party\verapdf).
; Downloaded during setup from the official sites, only when not already on the PC:
;   Tesseract (reads scanned pages, about 50 MB), Ollama (about 2.1 GB), then the chart model (about 3.5 GB).
; We download instead of packing them in, so their licences put no source-code duty on us.
; Installs for the current user only, so there is no administrator prompt.

#define AppVersion "0.2.0"
#define ChartModel "qwen3-vl:4b-instruct"
#define TesseractUrl "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
#define OllamaUrl "https://ollama.com/download/OllamaSetup.exe"

[Setup]
AppId={{0725770B-102C-43AE-9484-087B2C76D5B5}
AppName=Wayread
AppVersion={#AppVersion}
AppPublisher=Santosh Kompella
DefaultDirName={localappdata}\Programs\Wayread
DefaultGroupName=Wayread
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Wayread-Setup-{#AppVersion}
SetupIconFile=..\src\pdfaccess\assets\icon.ico
UninstallDisplayIcon={app}\PDFAccess.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Put a Wayread shortcut on the desktop"; Flags: unchecked

[Files]
Source: "..\dist\PDFAccess\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "third_party\jre\*"; DestDir: "{app}\java"; Flags: recursesubdirs ignoreversion
Source: "third_party\verapdf\*"; DestDir: "{app}\verapdf"; Excludes: "Uninstaller\*"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Wayread"; Filename: "{app}\PDFAccess.exe"
Name: "{group}\Uninstall Wayread"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Wayread"; Filename: "{app}\PDFAccess.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\TesseractSetup.exe"; Parameters: "/S /CurrentUser /D={localappdata}\Programs\Tesseract-OCR"; StatusMsg: "Installing Tesseract, which reads scanned pages..."; Check: NeedTesseract; Flags: waituntilterminated
Filename: "{tmp}\OllamaSetup.exe"; Parameters: "/VERYSILENT /NORESTART /SUPPRESSMSGBOXES"; StatusMsg: "Installing Ollama, which runs the chart model on this PC..."; Check: NeedOllama; Flags: waituntilterminated
Filename: "{localappdata}\Programs\Ollama\ollama app.exe"; StatusMsg: "Starting Ollama..."; Flags: nowait skipifdoesntexist
Filename: "{localappdata}\Programs\Ollama\ollama.exe"; Parameters: "pull {#ChartModel}"; StatusMsg: "Downloading the chart model, about 3.5 GB. This can take a while..."; Flags: waituntilterminated skipifdoesntexist
Filename: "{app}\PDFAccess.exe"; Description: "Start Wayread now"; Flags: nowait postinstall skipifsilent

[Code]
type
  TMemoryStatusEx = record
    dwLength, dwMemoryLoad: DWORD;
    ullTotalPhys, ullAvailPhys, ullTotalPageFile, ullAvailPageFile, ullTotalVirtual, ullAvailVirtual, ullAvailExtendedVirtual: Int64;
  end;

function GlobalMemoryStatusEx(var Buffer: TMemoryStatusEx): BOOL; external 'GlobalMemoryStatusEx@kernel32.dll stdcall';

var
  DownloadPage: TDownloadWizardPage;

function NeedTesseract: Boolean;
begin
  Result := not FileExists(ExpandConstant('{localappdata}\Programs\Tesseract-OCR\tesseract.exe'))
    and not FileExists(ExpandConstant('{commonpf64}\Tesseract-OCR\tesseract.exe'));
end;

function NeedOllama: Boolean;
begin
  Result := not FileExists(ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe'));
end;

// Say it plainly when the PC is small for the chart model, instead of letting charts fail later.
function InitializeSetup: Boolean;
var
  Memory: TMemoryStatusEx;
  GB: Int64;
begin
  Result := True;
  Memory.dwLength := SizeOf(Memory);
  if GlobalMemoryStatusEx(Memory) then begin
    GB := Memory.ullTotalPhys div (1024 * 1024 * 1024);
    if GB < 7 then
      MsgBox('This PC has ' + IntToStr(GB) + ' GB of memory. Wayread works fully, but describing charts needs about 8 GB, so charts will be slow.', mbInformation, MB_OK);
  end;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), SetupMessage(msgPreparingDesc), nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and (NeedTesseract or NeedOllama) then begin
    DownloadPage.Clear;
    if NeedTesseract then
      DownloadPage.Add('{#TesseractUrl}', 'TesseractSetup.exe', '');
    if NeedOllama then
      DownloadPage.Add('{#OllamaUrl}', 'OllamaSetup.exe', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
      except
        SuppressibleMsgBox('A part of Wayread could not be downloaded: ' + GetExceptionMessage + ' Check the internet connection and try again.', mbCriticalError, MB_OK, IDOK);
        Result := False;
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;
