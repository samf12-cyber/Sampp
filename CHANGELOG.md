# Changelog

## 1.6.0
- Lambdas & closures: `let f = fn(x) { return x*x; };` and arrow form
  `let f = fn(x) => x*x;`; call with `f(3)`, immediate call
  `(fn(x) => x*2)(21)`, nested lambdas, and returning a lambda from a
  function all work
- Closures capture outer variables **by value** at creation; changing the
  outer variable afterwards does not affect the closure
- `vec_map(v, f)`, `vec_filter(v, f)`, `vec_reduce(v, init, f)` and
  `vec_reduce(v, f)` (init 0) accept a lambda (inline or stored in a variable)
- Old numeric op codes (`vec_map(v, 1)`) still work but are deprecated;
  prefer lambdas
- New example `examples/lambda.spp`; Seditor, Setup and the VS Code
  extension are version 1.6.0, and the VS Code grammar highlights `fn`
  and the `=>` arrow

## 1.5.4
- Fix: `.spp` files now show the S++ file icon in Explorer. The installer
  wrote `DefaultIcon` as a quoted path, which Explorer ignores; it now
  writes an unquoted `%LOCALAPPDATA%\SamPlusPlus\spp-file.ico,0`, copies
  the icon to the install root, uses ProgID `SamPlusPlus.Source`, adds
  OpenWithProgids, removes the old ProgID, and notifies the shell
  (SHChangeNotify + ie4uinit -show). Uninstall removes the association.
  If the icon still looks stale, restart Explorer or sign out/in once.
- Fix: Seditor/`sampp --update` update check uses a 15s timeout with one
  retry and a correct message (repo is public; network/GitHub unreachable),
  instead of a 100s timeout and a misleading private-repo message

## 1.5.3
- Fix (important): stale incremental-cache chunks could make a fixed program
  keep running old code (e.g. the prime test still printed both "not prime"
  and "prime" after the 1.5.2 `end;` fix, because cached chunks from the old
  compiler were reused). The chunk cache key now includes a hash of the
  compiler file itself plus version, target (windows/linux) and `--checked`,
  so any compiler change recompiles every chunk; stale `chunk_*.o` files are
  pruned automatically. Deleting `.sampp-cache` once after updating is still
  a good idea.
- Fix: `sampp --update` and Seditor compare versions numerically
  (1.5.10 > 1.5.3), not as strings
- VS Code Compile & Run now uses `sampp --run` (temp exe, deleted) unless
  `sampp.keepExe` is true; Seditor already ran from temp
- Repo is now public: updates no longer need a GitHub token

## 1.5.2
- Fix: `end;`/`exit;` did not exit on Windows (it emitted a Linux syscall);
  now calls a runtime exit on both targets. Prime test: input 4 prints only
  "not prime", input 5 prints "prime"
- Fix: silenced `windows_runtime.c` empty-body compiler warning
- `sampp program.spp --run`: compile to a temp folder, run, delete the exe
  (no `.exe` beside your source); `--check`: validate only, no exe left
- VS Code Compile & Run and Seditor now run from temp and delete the exe;
  VS Code setting `sampp.keepExe` (default false) keeps it beside the source
- VS Code highlighting: `end`/`exit`/`class`/`extends`/`implements`/
  `interface`/`super`/`this`/`match`/`defer`/`foreach`/`loopwhile` and the
  full builtin list are recognized

## 1.5.1
- Editor renamed: Sam++ Studio is now **Seditor** (`Seditor.exe`), with a
  navy-on-white S++ icon; Setup and shortcuts use the new name/icon
- `.spp` files get the S++ file icon in Windows and open in Seditor
  (per-user association, removed on uninstall)
- VS Code extension: S++ file icon for `.spp`, extension icon

## 1.5.0
- Inheritance (`extends`), interfaces (`implements`), `super.method()`
- Typed function/method returns (`-> str`, `-> float`) and typed params,
  with return-type inference
- Exact compile-error line inside multi-line blocks
- Package manager: `sampp install/list/remove/search`, `import "pkg/x.spp";`
- Fix: strings ending in `f` (e.g. `"woof"`) were corrupted by f-strings
- LICENSE (MIT), CONTRIBUTING, CHANGELOG

## 1.4.1
- Sam++ Studio no longer crashes before install; finds Python/compiler
  beside itself, in the install folder, or on PATH
- Real Windows installer: SamPlusPlus-Setup.exe

## 1.4.0
- Classes and methods, typed vectors, standard library imports
- Compile-error line numbers, checked integer arithmetic (`--checked`)
- Larger string buffers

## 1.3.1
- Hardening round 2: string-aware comments, INT_MIN/-1, const enforced,
  inf/nan printing, defined shifts

## 1.3.0
- Comprehensions, f-strings, sets, JSON/regex/HTTP, matrix, more ML,
  Result-style errors, defer, match, import, threads, game math

## 1.1.0
- Data analysis and AI/ML builtins

## 1.0.0
- Windows compiler target, Sam++ Studio, VS Code extension, installer,
  self-update
