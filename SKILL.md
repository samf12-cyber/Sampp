---
name: sampp
description: Sam++ programming language and compiler. Read before changing the compiler, syntax, runtime, or examples.
---

# Sam++ Skill

Sam++ is Sam's own programming language. It is compiled, optimized, and safe.
Syntax is C++-style: semicolons and braces. No Python indentation rules.

## Golden rule

Every change to the compiler or language MUST also update this file
(`SKILL.md`) and `SYNTAX-fa.md` in the same change. If the code and this
file disagree, the change is not finished.

## Files

- `sampp.py` — the whole compiler (parser, codegen, assembly runtime).
- `hello.spp` — small demo. `features.spp` — functions/vector/input demo.
  `medium.spp` — floats/logic/foreach/file demo. `bench.spp` — speed test.
- `SYNTAX-fa.md` — Persian syntax guide for Sam.
- `.sampp-cache/` — incremental compile cache. Safe to delete.

## How it works

1. Source `.spp` is split into top-level chunks (one statement or block each).
2. Each chunk is compiled directly to x86-64 assembly (Intel syntax).
   There is no C++ intermediate step.
3. Chunks are cached by hash. The hash includes dependency hashes, so
   editing a chunk recompiles only it and chunks that depend on it.
4. Objects are linked with `gcc -O2 -s` into a native binary (~14 KB).

Run: `python3 sampp.py program.spp -o program && ./program`

## Language

```cpp
const PI = 3.14;
let name = "Sam";
let score = 442;
score += 10;
score++;
print "Hello " + name;
print score;
print PI * 2.0;

if score < 700 {
    print "road to 700";
} else if score == 700 {
    print "there";
} else {
    print "past";
}

loopwhile i = 0; i < 3; i = i + 1 {
    print i;
}
while score < 500 {
    score += 10;
    if score == 480 { continue; }
    if score > 490 { break; }
}

fn fib(n) {
    if n < 2 { return n; }
    return fib(n - 1) + fib(n - 2);
}
print fib(20);

let v = vec();
v = push(v, 10);
let a = [5, 3, 8, 1];
foreach x in a {
    print x;
}
print len(a);
print get(a, 0);
set(a, 0, 99);
print pop(a);

input y;
print y * 2;
```

### Types
- `int` — 64-bit signed. Division is integer division. `%` is remainder.
- `float` — 64-bit double, written with a dot: `3.14`, `2.0`.
  Mixing int and float promotes to float. No `%` on floats.
- `str` — `"text"`. `+` concatenates. `slen(s)` gives length.
- `vec` — growable vector of int64. `vec()`, `push`, `get`, `set`,
  `len`, `pop`, array literal `[1, 2, 3]`, `foreach x in v { }`.
- `true` / `false` are 1 / 0.

### Operators
- Math: `+ - * / %`, parentheses. Unary `-` and `!`.
- Compare: `== != > < >= <=`
- Logic: `&&`, `||`, `!`
- Assign: `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `x++`, `x--`
- Comments: `# ...` or `// ...`

### Built-in functions
- Vector: `vec()` `push(v, x)` `get(v, i)` `set(v, i, x)` `len(v)` `pop(v)`
- Math: `sqrt(x)` (float) `pow(a, b)` `abs(x)` `random(n)` -> 0..n-1
- String: `slen(s)`
- Time: `now()` (ms) `sleep(ms)`
- File: `write_file(path, text)` `append_file(path, text)` `read_file(path)` -> str
- String: `str_eq(a,b)` `char_at(s,i)` `substr(s,start,len)` `upper(s)` `lower(s)` `to_str(n)` `to_int(s)`
- Vector extra: `sort(v)` `reverse(v)` (in place, return v)
- Olympiad math: `gcd(a,b)` `min(a,b)` `max(a,b)` `is_prime(n)`
- Map (string keys): `let m = map(); m = map_set(m, "k", v); map_get(m, "k")` `map_has(m, "k")`
- Struct: `struct Player { hp; score; }` then `let p = Player(100, 442); p.score += 10; print p.hp;`
- Control: ternary `cond ? a : b`, `switch x { case 1 { } default { } }`, `do { } while cond;`
- `input_str name;` reads a line of text and declares name.
- Input: `input x;` reads one integer from stdin (declares x itself).
- `end;` or `exit;` stops the program immediately with exit code 0.

### Rules that keep it safe
- `push` must be assigned: `v = push(v, x);` — compile error otherwise.
- Vector index out of bounds -> `Sam++ panic: index out of bounds`, exit 1.
  Never a segfault.
- Division/modulo by zero -> `Sam++ panic: division by zero`, exit 1.
- Compile errors for: unknown variable, wrong argument count,
  printing a vector, arithmetic on a vector, `%` on floats,
  `break`/`continue` outside a loop, missing `;` or `}`.
- Functions: `fn name(a, b) { return expr; }`, up to 6 params, recursion OK.
  Params and locals live in registers; globals live in `.bss`.

## Compiler internals (for agents editing sampp.py)

- `RUNTIME_ASM` — hand-written assembly runtime: print int/str/float,
  string concat, vector ops, bump allocator over a 1 GB mmap,
  `read_int`, panic handlers, math/random/time/file helpers.
  WARNING: after any `.section .rodata` or `.bss`, switch back to `.text`
  before emitting code, or the binary segfaults.
- `CodeGen` — expression codegen. Result in `rax`; floats are bit patterns
  in `rax`, converted to `xmm0/xmm1` only for float ops.
- `StmtParser` — statement parser (`let/const/print/if/else/while/
  loopwhile/foreach/fn/return/input/break/continue`, compound assign).
- `gen_chunk` — one chunk -> one assembly function. Variables are kept in
  callee-saved registers (`rbx, r12-r15`) inside a chunk and written back
  to globals at chunk end. Function chunks skip global load/store.
- Optimizations: register allocation, constant folding, direct-operand
  ops (no push/pop), self-op peephole (`x = x + 1` -> `inc`), direct
  conditional jumps, inline `push` fast path, multiply-by-power-of-two
  shifts, print-with-newline single call, stripped binary.
- Benchmark: sum 0..100M in ~0.055s, same as g++ -O2 C++.

## Testing a change

```bash
cd ~/workspace/sampp
rm -rf .sampp-cache
python3 sampp.py medium.spp -o medium && ./medium
python3 sampp.py features.spp -o features && echo 21 | ./features
python3 sampp.py hello.spp -o hello && ./hello
python3 sampp.py bench.spp -o bench && time ./bench
```

All four must pass. Then update this file and `SYNTAX-fa.md`.

## Not yet implemented

- Dynamic dispatch / polymorphism through a parent-typed variable
  (dispatch is static, by the variable's declared class)
- Central package registry server (simple registry.json only, see v1.5)
- Generics/templates

## Windows, app, VS Code, update
- Windows target: `python sampp.py program.spp -o program --target windows` makes `program.exe`
  (needs mingw gcc; installer bundles llvm-mingw and sets `SAMPP_CC`).
- `sampp --version` (1.6.0) and `sampp --update` (checks GitHub Releases of
  public repo `samf12-cyber/Sampp`; token optional). Version compare is
  numeric/tuple-based, never string compare.
- `end;`/`exit;` call runtime `exit_prog` (Linux syscall / Windows exit(0) with flush); never emit a raw syscall in codegen (Windows ignores it).
- `sampp program.spp --run` compiles to temp, runs, deletes exe (no exe beside
  source); `--check` validates only, leaves no exe.
- Seditor (`studio/Program.cs`, WinForms): editor, Compile & Run (temp exe,
  deleted after run), Check for updates.
- VS Code extension (`vscode-extension/`): `.spp` highlighting (incl. end/exit/class/extends/interface/super/match/defer/foreach/loopwhile + all builtins), Compile & Run via `sampp --run` (temp exe, deleted; setting `sampp.keepExe`, default false, keeps exe beside source), Check for Updates.
- Installer (`installer/install.ps1`): installs to `%LOCALAPPDATA%\SamPlusPlus`, PATH,
  Desktop shortcut, VS Code extension.

## Data analysis + AI (v1.1)
- Stats: `vec_sum(v)` `vec_mean(v)` `vec_var(v)` `vec_std(v)` `vec_min(v)` `vec_max(v)` `dot(a,b)` `linspace(a,b,n)`
- Data: `csv_column("file.csv", col)` -> vec (skips header), `plot_ascii(v)`, `svg_plot("out.svg", v)`
- ML: `linreg_fit(xs, ys)` then `linreg_slope()` `linreg_intercept()` `linreg_predict(x)`;
  `kmeans(v, k)` -> labels vec; `mlp_xor(epochs)` trains a 2-8-1 neural net, returns accuracy %.
- String escapes `\n` and `\t` work in string literals.
- Example: `data_ai.spp`. All native compiled code, no interpreter overhead.

## Language strengths borrowed (v1.2)
- Python/Haskell/C#: `set_from/set_union/set_intersect/set_diff`, `vec_map(v,op)`
  (1 square 2 double 3 neg 4 inc 5 abs 6 cube), `vec_filter(v,op,x)`
  (1 >x 2 <x 3 even 4 odd 5 !=x 6 ==x), `vec_reduce(v,op)` (1 sum 2 product),
  `vec_slice/concat/contains/index/count`, `range_vec(a,b)`.
- Comprehension: `let s = [x * x for x in a if x % 2 == 1];`
- f-string: `print f"score={score}";` (int vars via to_str).
- Strings/JS: `str_contains/starts_with/ends_with/str_replace/str_trim/str_repeat`,
  `split_count/split_get/join_vec`, `map_to_json(m)`, `json_get_int(json,key)`,
  `regex_match(s,pat)` (`.` and `*`), `date_now()`, `env_get(name)`,
  `http_get(url)` (curl), `base64_encode`, `url_encode`.
- R/Julia stats+matrix: `vec_median/mode/percentile`, `correlation`, `vec_normalize`
  (0..1000), `mat_mul(a,b,n)`, `mat_transpose(a,n)`, `mat_vec_mul(a,x,n)` (flat row-major).
- More ML: `knn_predict(xs,ys,x,k)`, `stump_fit/predict`, `accuracy(pred,actual)`,
  `grad_descent(epochs)`, `logistic_fit/predict`, `shuffle_vec(v,seed)`.
- Rust Result: `ok_val/err_val/is_ok/unwrap/try_div` (encoded int), `assert_eq(a,b)`.
- Go: `defer stmt;` runs at program end LIFO; `parallel_sum(v,threads)` real threads.
- `match x { case 1 { } default { } }` alias of switch. `import "lib.spp";` inlines a module.
- Helpers: `clamp/sign/factorial/fib_fast/sieve_count/binary_search/hash_str/rand_range/group_count`.
- Examples: `collections.spp`, `ml2.spp`, `systems.spp`, `syntax2.spp`, `syntax3.spp` (+`lib.spp`).
- Game/olympiad math: `math_sin/cos/tan(deg)`, `math_log/exp`, `lerp(a,b,t1000)`,
  `dist/circle_hit/rect_hit/noise1d`, bits `bit_and/or/xor/not/shift_left/shift_right`,
  `lcm`, `pow_mod`, `chess_knight_moves(x,y)`. Example `game_math.spp`.

## Hardening (v1.3, brutal testing)
- Fixed: float literal in comparisons, `sqrt(int)`, split with empty separator
  (infinite loop), `char_at`/`substr` out of bounds, `kmeans k<=0`, `vec_mode([])`,
  matrix size larger than data, percentile outside 0..100, `http_get` command
  injection (only http/https, no shell metacharacters), unknown function now a
  compile error, import cycles detected.
- Recursion depth limit 10000 -> `Sam++ panic: stack overflow (recursion too deep)`.
- Index syntax: `x[1]` works like `get(x, 1)`.
- Fuzz: 60 random arithmetic expressions matched Python exactly.
- Regression example: `hardening.spp` (in test_all.sh).
- Known limits (updated v1.4): int64 overflow wraps by default (like C);
  use checked_add/sub/mul or --checked to panic instead. String buffers
  cap at 128KB (concat 256KB, file read 1MB), truncated, never overflow.
  File paths are the program's own responsibility (native program).

## Hardening round 2 (v1.3.1, morning brutal tests)
- Comment stripping is string-aware: `print "http://x/#y";` works
  (before, `//`/`#` inside any string broke compilation, incl. http_get URLs).
- `INT_MIN / -1` and `INT_MIN % -1` no longer SIGFPE: division by -1
  negates (wraps for INT_MIN, documented), modulo by -1 is 0.
- `random(n<=0)` -> 0, `pow_mod(a,e,m<=0)` and negative exponent -> 0,
  `sleep(ms<=0)` returns immediately (before: crash / hang).
- Float printing: `inf`, `-inf`, `nan` print as words, not garbage digits.
- `const` is enforced: assigning/`++`/`input`/`foreach`/`loopwhile` over a
  const name is a compile error.
- Defined shifts: `shift_left(a,b<0 or >=64)` -> 0; `shift_right` saturates
  to 0 / -1. `lcm(0,0)` -> 0, `gcd` always non-negative,
  `vec_min/vec_max` of empty vec -> 0.
- Chunk cache key (v1.5.3): hash of the compiler file bytes + VERSION +
  target (windows/linux) + `--checked` flag + chunk text + dependency hashes.
  ANY compiler change (even same VERSION, e.g. a hotfix via --update)
  recompiles all chunks; stale `chunk_*.o` are pruned. Root cause of the
  1.5.2 prime bug report: cache key was only VERSION+checked+chunk, so chunks
  compiled by the pre-fix compiler survived the fix and old code kept running
  ("not prime" then "prime"). Regression: `hardening2.spp` (in test_all.sh);
  manual check: prime input 4 -> only "not prime", input 5 -> "prime", and
  touching sampp.py forces compiled [0,1,2] on the next run.

## Weakness fixes (v1.4)
- Compile errors carry the source line: `Compile error: unknown variable zzz (line 3)`
  (line = start line of the top-level chunk/statement; imports report their line too).
- Classes/methods (C++ style, struct still works):
  `class Player { hp; score; fn init(h, s) { this.hp = h; this.score = s; }
  fn heal(n) { this.hp += n; return this.hp; } }`
  then `let p = Player(100, 442); print p.heal(10); print p.hp;`
  No `init` -> constructor takes all fields in order (like struct).
  Methods return int; receiver must be a variable or `this`. No inheritance yet.
- Typed vectors: `let names = str_vec(); names = push_str(names, "Sam");
  print get_str(names, 0); print names[0]; foreach n in names { print n; }`
  and `float_vec()` / `push_f(v, 1.5)` (int auto-converts) / `get_f(v, i)` /
  `set_f(v, i, x)` / `set_str(v, i, s)`. `len(v)` works for all.
- String buffers raised: most string ops 128KB, concat 256KB (truncates
  safely), `read_file` 1MB. Long-string test in `classes.spp` (80000 chars).
- Overflow: `checked_add(a,b)` `checked_sub` `checked_mul` always panic
  (`Sam++ panic: integer overflow`); compile flag `--checked` makes
  `+ - *`, `++`/`--`, compound assign and unary `-` panic on int64
  overflow (constant overflow is a compile error). Default still wraps.
- Stdlib: `import "std/math.spp";` resolves relative to the source file,
  then the compiler folder, then compiler `std/`. Shipped modules in
  `std/`: `math.spp` (square/cube/sum_to/is_even/is_odd/percent/digit_sum/
  reverse_int), `data.spp` (vec_avg_int/vec_range/count_positive/
  count_negative), `game.spp` (classes Vec2, Health). Installer copies `std/`.
- Bug fix found by stdlib: operator precedence `1 + x % 10` now parses as
  `1 + (x % 10)` (simple-operand fast path respects precedence).
- Example: `classes.spp` (in test_all.sh, incl. error-line and --checked tests).


## Weakness fixes (v1.5)
- Inheritance + interfaces:
  `interface Speaker { fn speak() -> str; }`
  `class Dog extends Animal implements Speaker { good;
    fn init(n, g) { super.init(n); this.good = g; }
    fn speak() -> str { return "woof"; } }`
  Parent fields come first, methods are inherited and can be overridden,
  `super.method(args)` calls the parent implementation, constructor
  (`init`) is inherited if not overridden. Compile errors for unknown
  parent, circular inheritance, redeclared inherited field, missing
  interface method. Dispatch is static (by variable's class).
- Typed returns: `fn greet(name: str) -> str { return "Hello " + name; }`,
  `fn area(r) -> float { return 3.14 * r * r; }`, methods too.
  Typed params: `name: str` or `str name` (also float).
  Inference without annotation: `fn f() { return "hi"; }` is str,
  `return x / 2.0;` is float. int auto-converts to declared float return;
  other mismatches are compile errors.
- Exact error lines inside multi-line blocks: the error reports the line
  of the failing statement, not just the top-level chunk start.
- Package manager: `sampp install <name> [--registry <url-or-path>]`,
  `sampp install <https://.../pkg.spp | ./local.spp>`, `sampp list`,
  `sampp remove <name>`, `sampp search [text]`. Registry is a simple
  `registry.json` (`{"packages": {"name": {"version", "description",
  "url"}}}`); default `$SAMPP_REGISTRY` or the Sampp repo registry.json
  (needs the repo public, or pass a local registry file). Packages
  install to `std/packages/<name>/<name>.spp`, used via
  `import "pkg/<name>.spp";`. Name validation, 5MB cap, .spp only.
  Example package: `packages/hello_pkg.spp` + root `registry.json`.
- Bug fix: f-string transform no longer eats strings ending in f
  (`print "woof";` was corrupted before v1.5).
- Example: `oop.spp` (in test_all.sh, incl. exact-line and package tests).

- v1.5.4: .spp Explorer icon fixed (unquoted DefaultIcon `spp-file.ico,0`, ProgID `SamPlusPlus.Source`, SHChangeNotify); Seditor/`--update` 15s timeout + retry, no private-repo message.

## Lambdas & closures (v1.6.0)
- `let f = fn(x) { return x*x; };` and arrow `let f = fn(x) => x*x;`; call `f(3)`; immediate `(fn(x) => x*2)(21)`.
- Closures capture outer variables **by value** at creation: later changes to the outer variable do not affect the closure. Nested lambdas and returning a lambda from a function work (`fn make_adder(n) { return fn(x) => x+n; }`).
- Pass lambdas to `vec_map(v, f)`, `vec_filter(v, f)`, `vec_reduce(v, init, f)` or `vec_reduce(v, f)` (init 0). Inline `vec_map(v, fn(x) => x+1)` works.
- Old numeric op codes (`vec_map(v, 1)`) still work but are **deprecated**; prefer lambdas.
- Lambda parameters/returns are int by default; `fn(x) -> str => "hi"` / string-return inference supported. Captured values are int-typed.
