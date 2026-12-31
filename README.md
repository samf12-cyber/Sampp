# Sam++

Sam's own programming language: a compiled language with direct x86-64 assembly backend,
Blood-style incremental compilation, a dedicated Windows app (Sam++ Studio) and a VS Code extension.

## Install (Windows)
Download the latest release zip, extract it, and run `install.ps1` in PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
**Do not run `SamPlusPlusStudio.exe` directly from the extracted Downloads folder** —
Python and the Windows toolchain are not in the zip; the installer downloads them.
Run `install.ps1` first, then open Sam++ Studio from the Desktop shortcut.
(Studio 1.4.1+ also finds an existing install in `%LOCALAPPDATA%\SamPlusPlus`
or a system Python, and shows a friendly message instead of crashing.)

It installs to `%LOCALAPPDATA%\SamPlusPlus`, adds the `sampp` command, creates a Desktop
shortcut for Sam++ Studio, and installs the VS Code extension.

## Use
```
sampp hello.spp -o hello --target windows
.\hello.exe
sampp --version
sampp --update
```

## Update
`sampp --update` or **Check for updates** in Sam++ Studio / VS Code.
The repo is private, so set `SAMPP_GITHUB_TOKEN` with a token that can read releases.

Standard library: `import "std/math.spp";` (also `std/data.spp`, `std/game.spp`).
Classes, typed vectors (`str_vec`/`float_vec`), `--checked` overflow mode and
compile-error line numbers since v1.4.

Syntax guide: [SYNTAX-fa.md](SYNTAX-fa.md) · Agent skill: [SKILL.md](SKILL.md)
