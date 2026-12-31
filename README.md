# Sam++

Sam's own programming language: a compiled language with direct x86-64 assembly backend,
Blood-style incremental compilation, a dedicated Windows editor (**Seditor**) with an S++ icon and a VS Code extension.

**Current version: 1.6.0**

## Install (Windows)
Download **SamPlusPlus-Setup.exe** from the latest release and double-click it.
No admin needed. It installs to `%LOCALAPPDATA%\SamPlusPlus`, downloads Python
and the Windows toolchain, adds the `sampp` command to PATH, creates Desktop
and Start Menu shortcuts for Seditor, installs the VS Code extension,
registers `.spp` files with the S++ icon to open in Seditor,
and registers an uninstaller (Settings > Apps > Sam++).
Silent install: `SamPlusPlus-Setup.exe /S`

## Use
```
sampp hello.spp -o hello --target windows
.\hello.exe
sampp --version
sampp --update
sampp hello.spp --run    # compile to temp, run, delete exe (nothing beside source)
sampp hello.spp --check  # validate only, no exe
```

VS Code **Sam++: Compile & Run** and Seditor also run from a temp folder and
delete the exe; set `sampp.keepExe` to `true` in VS Code settings to keep the
`.exe` beside your `.spp` file.

## Update
`sampp --update` or **Check for updates** in Seditor / VS Code.
The repo is public, so updates work without a token (`SAMPP_GITHUB_TOKEN` is still honored if set).

Standard library: `import "std/math.spp";` (also `std/data.spp`, `std/game.spp`).
Lambdas & closures (`let f = fn(x) => x*x;`, capture by value, `vec_map`/`vec_filter`/`vec_reduce` with a lambda; see `examples/lambda.spp`), classes with inheritance and interfaces, typed returns (`-> str` / `-> float`),
typed vectors (`str_vec`/`float_vec`), `--checked` overflow mode, exact
compile-error lines, data analysis + ML builtins, and a package manager:

```
sampp install hello_pkg
sampp list
```
then `import "pkg/hello_pkg.spp";` in your program.

See [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md) and
[LICENSE](LICENSE) (MIT).

Syntax guide: [SYNTAX-fa.md](SYNTAX-fa.md) · Agent skill: [SKILL.md](SKILL.md)
