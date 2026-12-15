#!/bin/bash
set -eu
export TMPDIR=/mnt/ios26-build/tmp
mkdir -p hostbin
for c in clang clang++; do
 printf '#!/bin/bash\nexec /usr/bin/%s -include bsd/string.h "$@" -lbsd\n' "$c" > hostbin/$c
 chmod +x hostbin/$c
done
PATH="$PWD/hostbin:$PATH" python3 -B kk/tools/tests/test-annibale-ipa-qmap.py >qmap.log 2>&1 || head -5 qmap.log
PATH="$PWD/hostbin:$PATH" python3 -B kk/tools/tests/test_challenger_m6_backlight.py --mutations --output-dir bl >bl.log 2>&1 || head -6 bl/source/compile.log
python3 -B -u - <<'PY' >ipa.log 2>&1
import runpy
x=runpy.run_path('rm/scripts/kernel/test_ipa_v55_host.py')
for k in ['check_pure_lf','check_static_invariants','run_asan_ubsan_tests']:
 x[k]()
PY
