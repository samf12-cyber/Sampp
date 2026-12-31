# Sam++

Sam's own programming language: a compiled language with direct x86-64 assembly backend,
Blood-style incremental compilation, a dedicated Windows app (Sam++ Studio) and a VS Code extension.

## Install (Windows)
Download **SamPlusPlus-Setup.exe** from the latest release and double-click it.
No admin needed. It installs to `%LOCALAPPDATA%\SamPlusPlus`, downloads Python
and the Windows toolchain, adds the `sampp` command to PATH, creates Desktop
and Start Menu shortcuts for Sam++ Studio, installs the VS Code extension,
and registers an uninstaller (Settings > Apps > Sam++).
Silent install: `SamPlusPlus-Setup.exe /S`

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
