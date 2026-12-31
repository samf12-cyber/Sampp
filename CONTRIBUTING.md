# Contributing to Sam++

Thanks for helping with Sam++!

## Golden rule
Every compiler/language change must update `SKILL.md` and `SYNTAX-fa.md`
in the same change, and `./test_all.sh` must pass.

## Development
- Compiler: `sampp.py` (single file, x86-64 assembly backend).
- Run tests: `./test_all.sh`
- Examples live in `examples/`, standard library in `std/`.
- Packages: add an entry to `registry.json` pointing at a `.spp` file
  (see `packages/hello_pkg.spp`).

## Pull requests
Keep changes small, add a regression example/test for bug fixes, and
describe what changed and how you tested it.
