# Source checkout installer. Requires .NET 10 SDK and Python 3.11+.
param([switch]$SkipModel)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
$Payload = Join-Path $Root "dist/windows-x64"
dotnet publish (Join-Path $PSScriptRoot "MeetingRecorder") -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o $Payload
if ($LASTEXITCODE -ne 0) { throw "Windows build failed." }
$InstallerArgs = @((Join-Path $Root "packaging/install.py"), "--resources", $Root, "--binary", (Join-Path $Payload "meeting-recorder.exe"), "--add-path")
if ($SkipModel) { $InstallerArgs += "--skip-model" }
py -3 @InstallerArgs
if ($LASTEXITCODE -ne 0) { throw "Installation failed." }
