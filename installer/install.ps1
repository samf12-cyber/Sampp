# Sam++ installer for Windows
$ErrorActionPreference = 'Stop'
$dest = Join-Path $env:LOCALAPPDATA 'SamPlusPlus'
New-Item -ItemType Directory -Force $dest | Out-Null
Write-Host "Installing Sam++ to $dest"
Write-Host 'IMPORTANT: run this installer first; do not run SamPlusPlusStudio.exe directly from Downloads.'

Copy-Item "$PSScriptRoot\sampp.py" $dest -Force
Copy-Item "$PSScriptRoot\SamPlusPlusStudio.exe" $dest -Force
if (Test-Path "$PSScriptRoot\sampp-vscode.vsix") { Copy-Item "$PSScriptRoot\sampp-vscode.vsix" $dest -Force }
foreach ($f in (Get-ChildItem "$PSScriptRoot\*.spp" -ErrorAction SilentlyContinue | ForEach-Object Name) + @('SKILL.md','SYNTAX-fa.md','README.md')) {
  if (Test-Path "$PSScriptRoot\$f") { Copy-Item "$PSScriptRoot\$f" $dest -Force }
}

if (Test-Path "$PSScriptRoot\std") { Copy-Item "$PSScriptRoot\std" $dest -Recurse -Force }

if (-not (Test-Path "$dest\python\python.exe")) {
  Write-Host 'Downloading Python (embeddable)...'
  Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile "$env:TEMP\python-embed.zip"
  Expand-Archive "$env:TEMP\python-embed.zip" "$dest\python" -Force
}
if (-not (Test-Path "$dest\toolchain\bin\x86_64-w64-mingw32-gcc.exe")) {
  Write-Host 'Downloading Windows toolchain (llvm-mingw)...'
  Invoke-WebRequest 'https://github.com/mstorsjo/llvm-mingw/releases/download/20251216/llvm-mingw-20251216-ucrt-x86_64.zip' -OutFile "$env:TEMP\llvm-mingw.zip"
  Expand-Archive "$env:TEMP\llvm-mingw.zip" "$env:TEMP\llvm-mingw" -Force
  $src = Get-ChildItem "$env:TEMP\llvm-mingw" -Directory | Select-Object -First 1
  New-Item -ItemType Directory -Force "$dest\toolchain" | Out-Null
  Copy-Item "$($src.FullName)\*" "$dest\toolchain" -Recurse -Force
}

# sampp command
@"
@echo off
set SAMPP_CC=$dest\toolchain\bin\x86_64-w64-mingw32-gcc.exe
"$dest\python\python.exe" "$dest\sampp.py" %*
"@ | Set-Content "$dest\sampp.cmd" -Encoding ASCII

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($userPath -notlike "*$dest*") {
  [Environment]::SetEnvironmentVariable('Path', "$userPath;$dest", 'User')
}

# Desktop shortcut
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut("$env:USERPROFILE\Desktop\Sam++ Studio.lnk")
$link.TargetPath = "$dest\SamPlusPlusStudio.exe"
$link.Save()

# VS Code extension
$code = Get-Command code -ErrorAction SilentlyContinue
if ($code -and (Test-Path "$dest\sampp-vscode.vsix")) {
  Write-Host 'Installing VS Code extension...'
  & code --install-extension "$dest\sampp-vscode.vsix" --force
} else {
  Write-Host 'VS Code CLI not found; install the extension manually from sampp-vscode.vsix'
}

Write-Host ''
Write-Host 'Sam++ installed. Open Sam++ Studio from the Desktop, or run: sampp hello.spp -o hello --target windows'
Write-Host 'Update anytime: sampp --update  (or Check for updates in Sam++ Studio)'
