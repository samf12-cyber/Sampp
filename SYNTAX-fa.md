# راهنمای سینتکس Sam++

## متغیر
```
let score = 442;
score = score + 10;
```
- `let` فقط بار اول لازم است.
- نوع متغیر از مقدارش فهمیده می‌شود: عدد یا رشته.

## چاپ
```
print score;
print "Hello Sam";
print "Score: " + score;
```
- هر `print` یک خط چاپ می‌کند و خودش به خط بعد می‌رود.
- با `+` می‌توانی رشته و عدد را به هم بچسبانی.

## ریاضی
```
let a = 10;
let b = 3;
print a + b;
print a - b;
print a * b;
print a / b;
print a % b;
print (a + b) * 2;
```
- اولویت عملگرها مثل ریاضی است: اول `*` و `/` و `%`، بعد `+` و `-`.
- تقسیم، تقسیم صحیح است: `10 / 3` می‌شود `3`.
- `%` باقی‌مانده است: `10 % 3` می‌شود `1`.

## شرط
```
if score < 700 {
    print "road to 700";
}
```
- آخر هر دستور `;` می‌آید.
- بدنه داخل آکولاد `{ }` است؛ تورفتگی مهم نیست، هرطور خواستی بنویس.
- مقایسه‌ها: `==` `!=` `>` `<` `>=` `<=`

## حلقه loopwhile
```
loopwhile i = 0; i < 3; i = i + 1 {
    print i;
}
```
- سه بخش دارد، مثل `for` در C++: شروع؛ شرط؛ قدم.
- متغیر حلقه همان‌جا ساخته می‌شود و `let` نمی‌خواهد.
- تا وقتی شرط درست است، بدنه اجرا می‌شود.

## کامنت
```
# این خط اجرا نمی‌شود
```

## برنامه کامل
```
let name = "Sam"
let score = 442
print "Hello " + name
print score + 258
if score < 700 {
    print "road to 700";
}
loopwhile i = 0; i < 3; i = i + 1 {
    score = score + 10;
    print score;
}
```

خروجی:
```
Hello Sam
700
road to 700
452
462
472
```


## تابع
```
fn fib(n) {
    if n < 2 {
        return n;
    }
    return fib(n - 1) + fib(n - 2);
}
print fib(20);
```
- تابع می‌تواند خودش را صدا بزند (بازگشت).
- تا ۶ پارامتر.

## وکتور
```
let v = vec();
v = push(v, 10);
v = push(v, 20);
print len(v);
print get(v, 0);
set(v, 0, 99);
print pop(v);
```
- `vec()` وکتور خالی می‌سازد؛ خودش بزرگ می‌شود.
- `push` را همیشه با انتساب بنویس: `v = push(v, x);` چون موقع بزرگ شدن ممکن است جابه‌جا شود.
- `get` و `set` با اندیس از صفر، `len` طول، `pop` آخرین عضو را برمی‌دارد.

## while و else
```
let x = 0;
while x < 3 {
    x = x + 1;
}
if x == 3 {
    print "three";
} else {
    print "other";
}
```

## ورودی
```
input y;
print y * 2;
```
- یک عدد صحیح از کاربر می‌خواند.


## چیزهای جدید سطح متوسط
```
const PI = 3.14;
print PI * 2.0;
print sqrt(16.0);
let a = [5, 3, 8, 1];
foreach x in a {
    print x;
}
let i = 0;
while true {
    i++;
    if i == 3 { continue; }
    if i > 5 { break; }
}
if i > 3 && i < 10 || false {
    print "ok";
}
print pow(2, 10);
print abs(0 - 42);
print slen("Sam++");
print random(100);
write_file("out.txt", "hello");
print read_file("out.txt");
```
- عدد اعشاری با نقطه نوشته می‌شود: `3.14`
- `const` ثابت، `true` و `false`، کامنت با `#` یا `//`
- عملگرها: `&&` `||` `!` و `+=` `-=` `*=` `/=` `%=` و `x++` و `x--`
- آرایه آماده: `[5, 3, 8, 1]` و حلقه `foreach x in a { }`
- `break` و `continue` داخل حلقه‌ها
- توابع آماده: `sqrt` `pow` `abs` `random` `slen` `now` `sleep` `write_file` `read_file`

- `end;` یا `exit;` برنامه را همان‌جا تمام می‌کند.
- `input NUM;` خودش متغیر را می‌سازد؛ قبلش `let` لازم نیست.

## استراکت، مپ و چیزهای شخصی سام
```
struct Player {
    hp;
    score;
}
let p = Player(100, 442);
p.score += 258;
print p.score;
let m = map();
m = map_set(m, "chess", 700);
print map_get(m, "chess");
let a = sort([9, 3, 7, 1]);
print gcd(48, 36);
print is_prime(97);
print upper("sam");
print substr("SamPlusPlus", 3, 4);
let x = 7;
print x > 5 ? "big" : "small";
switch x {
    case 7 { print "seven"; }
    default { print "other"; }
}
input_str name;
print "Hello " + name;
```
- توابع آماده جدید: `sort` `reverse` `gcd` `min` `max` `is_prime` `str_eq` `char_at` `substr` `upper` `lower` `to_str` `to_int` `append_file`
- مپ با کلید رشته‌ای: `map` و `map_set` و `map_get` و `map_has`
- حلقه `do { } while cond;` هم هست.

## آنالیز دیتا و هوش مصنوعی
```
let scores = [442, 510, 580, 640, 700];
print vec_mean(scores);
print vec_std(scores);
plot_ascii(scores);
svg_plot("scores.svg", scores);
linreg_fit([1, 2, 3, 4, 5], [3, 5, 7, 9, 11]);
print linreg_predict(10);
print mlp_xor(3000);
```
- آمار: `vec_sum` و `vec_mean` و `vec_var` و `vec_std` و `vec_min` و `vec_max` و `dot` و `linspace`
- دیتا: `csv_column` و `plot_ascii` و `svg_plot`
- یادگیری ماشین: `linreg_fit` و `linreg_predict` و `kmeans` و `mlp_xor` (شبکه عصبی)

## قابلیت‌های گرفته‌شده از زبان‌های دیگر (۱.۲)
```
let squares = [x * x for x in [1, 2, 3, 4, 5] if x % 2 == 1];
print vec_sum(squares);
let score = 700;
print f"score={score}";
defer print "cleanup done";
match score {
    case 700 { print "there"; }
    default { print "road"; }
}
```
- مجموعه و تابعی: `set_from` و `set_union` و `vec_map` و `vec_filter` و `vec_reduce` و `range_vec`
- رشته و JSON: `str_replace` و `split_get` و `join_vec` و `map_to_json` و `regex_match`
- آمار و ماتریس: `vec_median` و `correlation` و `mat_mul` و `mat_transpose`
- ML بیشتر: `knn_predict` و `logistic_fit` و `accuracy` و `shuffle_vec`
- خطای امن Rust: `try_div` و `is_ok` و `unwrap`؛ موازی Go: `parallel_sum` و `defer`
- ماژول: `import "lib.spp";`
- ریاضی بازی و المپیاد: `math_sin` و `lerp` و `dist` و `circle_hit` و `noise1d` و `pow_mod` و `chess_knight_moves`
- ایندکس: `x[1]` مثل `get(x, 1)` کار می‌کند. بازگشت عمیق‌تر از ۱۰۰۰۰ با پیام panic متوقف می‌شود، کرش نمی‌کند.

## سخت‌گیری نسخه ۱.۳.۱
- داخل رشته، `//` و `#` کامنت حساب نمی‌شوند: `print "http://example.com/a#b";` درست کار می‌کند.
- تقسیم و باقیمانده بر ‎-۱‎ دیگر کرش نمی‌کند؛ `random(0)` و `pow_mod(2, 10, 0)` صفر می‌دهند و `sleep` منفی فوری برمی‌گردد.
- چاپ اعشاری خاص: `inf` و `-inf` و `nan` با همین اسم چاپ می‌شوند.
- `const` واقعی شد: تغییر دادن مقدار ثابت خطای کامپایل می‌دهد.

## کلاس، وکتور تایپ‌دار و کتابخانه استاندارد (۱.۴)
```
import "std/math.spp";
class Player {
    hp;
    score;
    fn init(h, s) { this.hp = h; this.score = s; }
    fn heal(n) { this.hp += n; return this.hp; }
}
let p = Player(100, 442);
print p.heal(10);
let names = str_vec();
names = push_str(names, "Sam");
print get_str(names, 0);
let xs = float_vec();
xs = push_f(xs, 1.5);
print get_f(xs, 0);
print square(12);
print checked_add(40, 2);
```
- کلاس با `class` و متد با `fn` داخلش؛ `this` یعنی خود آبجکت و `init` سازنده است. اگر `init` نباشد، سازنده همه فیلدها را به ترتیب می‌گیرد (مثل استراکت).
- وکتور رشته‌ای: `str_vec` و `push_str` و `get_str` و `set_str`؛ وکتور اعشاری: `float_vec` و `push_f` و `get_f` و `set_f`. ایندکس `names[0]` و `foreach` هم تایپ درست می‌دهند.
- خطای کامپایل شماره خط دارد: `Compile error: unknown variable zzz (line 3)`.
- بافر رشته‌ها بزرگ شد: بیشتر عملیات رشته‌ای ۱۲۸KB، چسباندن رشته‌ها ۲۵۶KB و خواندن فایل ۱MB؛ بیشتر از آن بریده می‌شود، سرریز نمی‌کند.
- سرریز عدد صحیح: پیش‌فرض مثل C می‌پیچد؛ `checked_add` و `checked_sub` و `checked_mul` هنگام سرریز panic می‌دهند و فلگ `--checked` همین را برای `+` و `-` و `*` فعال می‌کند.
- کتابخانه استاندارد: `import "std/math.spp";` و `import "std/data.spp";` و `import "std/game.spp";` (کلاس‌های Vec2 و Health)؛ اول کنار فایل برنامه، بعد کنار کامپایلر جستجو می‌شود.


## ارث‌بری، اینترفیس، برگشت رشته و اعشار و پکیج (۱.۵)
```
interface Speaker { fn speak() -> str; }
class Animal {
    name;
    fn init(n) { this.name = n; }
    fn speak() -> str { return "..."; }
}
class Dog extends Animal implements Speaker {
    good;
    fn init(n, g) { super.init(n); this.good = g; }
    fn speak() -> str { return "woof"; }
}
let d = Dog(7, 1);
print d.speak();
fn greet(name: str) -> str { return "Hello " + name; }
fn area(r) -> float { return 3.14 * r * r; }
print greet("Sam");
print area(2);
```
- `extends` یعنی ارث‌بری: فیلدها و متدهای پدر می‌آیند، متد هم‌نام بازنویسی می‌شود و `super.method(...)` نسخه پدر را صدا می‌زند. سازنده `init` هم اگر بازنویسی نشود به ارث می‌رسد.
- `implements` یعنی کلاس قول می‌دهد متدهای اینترفیس را داشته باشد؛ اگر نداشته باشد خطای کامپایل می‌گیری.
- نوع برگشتی با `-> str` و `-> float` مشخص می‌شود؛ بدون آن هم از روی `return` فهمیده می‌شود. پارامتر تایپ‌دار: `name: str`.
- شماره خط خطا حالا دقیقاً خط همان دستور داخل بلوک چندخطی است.
- پکیج‌منیجر: `sampp install hello_pkg` و `sampp list` و `sampp remove hello_pkg` و `sampp search`؛ بعد در برنامه: `import "pkg/hello_pkg.spp";`. رجیستری یک فایل ساده `registry.json` است و سرور مرکزی ندارد؛ تا وقتی ریپو خصوصی است با `--registry` فایل محلی بده یا مستقیم فایل `.spp` نصب کن.


## اجرا بدون ساختن exe (نسخه ۱.۵.۲)
- `sampp program.spp --run` کامپایل می‌کند، اجرا می‌کند و exe موقت را پاک می‌کند؛ کنار فایلت exe نمی‌سازد.
- `sampp program.spp --check` فقط خطاها را چک می‌کند و exe نمی‌سازد.
- در VS Code و Seditor هم Compile & Run از پوشه موقت اجرا می‌شود؛ در VS Code تنظیم `sampp.keepExe` را true کن اگر exe را کنار فایل می‌خواهی.

## رفع کش قدیمی (نسخه ۱.۵.۳)
- علت باگ پرایم: تکه‌های کامپایل‌شدهٔ قدیمی در پوشهٔ `.sampp-cache` مانده بودند و برنامهٔ اصلاح‌شده هنوز کد قدیمی را اجرا می‌کرد (هم «not prime» چاپ می‌شد هم «prime»).
- حالا کلید کش شامل هش خود فایل کامپایلر + نسخه + مقصد (ویندوز/لینوکس) + فلگ `--checked` است؛ هر تغییری در کامپایلر همهٔ تکه‌ها را دوباره کامپایل می‌کند و فایل‌های قدیمی `chunk_*.o` خودکار پاک می‌شوند.
- بعد از نصب نسخهٔ جدید، یک بار پوشهٔ `.sampp-cache` کنار برنامه‌ات و `program.exe` قدیمی روی دسکتاپ را پاک کن.
- در VS Code دکمهٔ Compile & Run با `--run` اجرا می‌شود (exe موقت و پاک‌شونده)؛ فقط اگر تنظیم `sampp.keepExe` را true کنی exe کنار فایل می‌ماند. Seditor هم از پوشهٔ موقت اجرا می‌کند.
- مخزن گیت‌هاب عمومی شد؛ آپدیت دیگر توکن نمی‌خواهد.

- v1.5.4: .spp Explorer icon fixed (unquoted DefaultIcon, ProgID SamPlusPlus.Source, shell notify); update check 15s timeout + retry, public-repo message.

## لامبدا و کلوزر (نسخه ۱.۶)
- `let f = fn(x) { return x*x; };` و شکل کوتاه `let f = fn(x) => x*x;` و صدا زدن با `f(3)`.
- کلوزر متغیرهای بیرونی را **با مقدار** می‌گیرد؛ تغییر بعدی متغیر بیرونی روی کلوزر اثر ندارد.
- استفاده در `vec_map(v, f)` و `vec_filter(v, f)` و `vec_reduce(v, 0, fn(acc, x) => acc + x)`.
- کدهای عددی قدیمی مثل `vec_map(v, 1)` هنوز کار می‌کنند ولی منسوخ‌اند؛ لامبدا بهتر است.
