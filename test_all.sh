#!/bin/bash
set -e
cd ~/workspace/sampp
rm -rf .sampp-cache
python3 sampp.py hello.spp -o hello >/dev/null && ./hello > /tmp/out.txt
grep -q "road to 700" /tmp/out.txt
python3 sampp.py features.spp -o features >/dev/null && echo 21 | ./features > /tmp/out.txt
grep -q 6765 /tmp/out.txt
python3 sampp.py medium.spp -o medium >/dev/null && ./medium > /tmp/out.txt
grep -q "logic ok" /tmp/out.txt
python3 sampp.py prime.spp -o prime >/dev/null
[ "$(echo 97 | ./prime)" = "prime" ]
[ "$(echo 91 | ./prime)" = "not prime" ]
python3 sampp.py bench.spp -o bench >/dev/null && ./bench > /tmp/out.txt
grep -q 4999999950000000 /tmp/out.txt
python3 sampp.py personal.spp -o personal >/dev/null && echo Sam | ./personal > /tmp/out.txt
grep -q "Hello Sam" /tmp/out.txt
grep -q "seven" /tmp/out.txt
python3 sampp.py data_ai.spp -o data_ai >/dev/null && ./data_ai > /tmp/out.txt
grep -q "675" /tmp/out.txt
rm -f data.csv scores.svg
for f in collections ml2 systems syntax2 syntax3 game_math; do python3 sampp.py $f.spp -o $f >/dev/null && ./$f > /tmp/out.txt || exit 1; done
./syntax3 > /tmp/out.txt && grep -q "cleanup done" /tmp/out.txt
python3 sampp.py hardening.spp -o hardening >/dev/null && ./hardening > /tmp/out.txt
grep -qx "2" /tmp/out.txt
grep -qx -- "-1" /tmp/out.txt
grep -qx "20" /tmp/out.txt
python3 sampp.py hardening2.spp -o hardening2 >/dev/null && ./hardening2 > /tmp/out.txt
grep -qx "http://example.com/a#b" /tmp/out.txt
grep -qx -- "-9223372036854775808" /tmp/out.txt
grep -qx "inf" /tmp/out.txt
grep -qx "nan" /tmp/out.txt
python3 sampp.py classes.spp -o classes >/dev/null && ./classes > /tmp/out.txt
grep -qx "110" /tmp/out.txt
grep -qx "700" /tmp/out.txt
grep -qx "Lucy" /tmp/out.txt
grep -qx "4" /tmp/out.txt
grep -qx "144" /tmp/out.txt
grep -qx "80000" /tmp/out.txt
printf 'let x = 1;\nprint zzz;\n' > /tmp/sampp_err.spp
python3 sampp.py /tmp/sampp_err.spp -o /tmp/sampp_err 2>/tmp/err.txt || true
grep -q "(line 2)" /tmp/err.txt
printf 'let x = 9223372036854775807;\nprint x + 1;\n' > /tmp/sampp_ov.spp
python3 sampp.py /tmp/sampp_ov.spp -o /tmp/sampp_ov --checked >/dev/null
if /tmp/sampp_ov 2>/tmp/err.txt; then exit 1; fi
grep -q "integer overflow" /tmp/err.txt
python3 sampp.py oop.spp -o oop >/dev/null && ./oop > /tmp/out.txt
grep -qx "woof" /tmp/out.txt
grep -qx "..." /tmp/out.txt
grep -qx "animal" /tmp/out.txt
grep -qx "Hello Sam" /tmp/out.txt
grep -qx "12.56" /tmp/out.txt
grep -qx "inferred str" /tmp/out.txt
printf 'let x = 1;\nif x {\n    print x;\n    print zzz;\n}\n' > /tmp/sampp_err2.spp
python3 sampp.py /tmp/sampp_err2.spp -o /tmp/sampp_err2 2>/tmp/err.txt || true
grep -q "(line 4)" /tmp/err.txt
printf '{"packages":{"hello_pkg":{"version":"1.0.0","description":"t","url":"%s/packages/hello_pkg.spp"}}}' "$PWD" > /tmp/sampp_registry.json
python3 sampp.py install hello_pkg --registry /tmp/sampp_registry.json > /tmp/out.txt
grep -q "Installed hello_pkg" /tmp/out.txt
python3 sampp.py list | grep -qx "hello_pkg"
printf 'import "pkg/hello_pkg.spp";\nprint hello_pkg();\n' > /tmp/sampp_usepkg.spp
python3 sampp.py /tmp/sampp_usepkg.spp -o /tmp/sampp_usepkg >/dev/null && /tmp/sampp_usepkg > /tmp/out.txt
grep -qx "hello from package" /tmp/out.txt
printf 'print "a";\nend;\nprint "b";\n' > /tmp/sampp_run.spp
python3 sampp.py /tmp/sampp_run.spp --run > /tmp/out.txt
grep -qx "a" /tmp/out.txt
[ ! -e /tmp/sampp_run ] && [ ! -e /tmp/sampp_run.exe ]
python3 sampp.py /tmp/sampp_run.spp --check > /tmp/out.txt
grep -q "check ok" /tmp/out.txt
[ ! -e /tmp/sampp_run ] && [ ! -e /tmp/sampp_run.exe ]
python3 sampp.py lambda.spp -o lambda >/dev/null && ./lambda > /tmp/out.txt
grep -qx "81" /tmp/out.txt
grep -qx "40" /tmp/out.txt
grep -qx "410" /tmp/out.txt
grep -qx "14" /tmp/out.txt
echo ALL TESTS PASS
