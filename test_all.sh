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
echo ALL TESTS PASS
