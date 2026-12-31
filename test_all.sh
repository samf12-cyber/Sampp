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
echo ALL TESTS PASS
