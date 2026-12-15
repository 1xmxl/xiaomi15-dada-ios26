#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 build96.py baseline |tee control.log
set -eo pipefail
mkdir -p tmp
python3 test_extra.py |tee extra96.log
python3 test_cpu.py | tee cpu-tests.log
(set -eo pipefail;for i in efs qmux;do gcc -no-pie -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -Inewinc -Inewinc/sys test_$i.c -o test_$i;./test_$i;done) | tee radio-tests.log
python3 build96.py >build96.log 2>&1 || { head -15 build96.log|cut -c1-200; exit 1; }
tail -3 build96.log
llvm-objdump -d --no-show-raw-insn perf96-kernel |grep -E 'bl[[:space:]].*<_(hakios_nx789j_modem_init|hakios_bb_bridge_start|hakios_bb_efs_check_layout|hakios_bb_qmux_current96)>' | tee calls96.log
sha256sum redwood_ufs.c redwood_input.c hakios_dada_cpu.c hakios_bb_efs.c hakios_bb_qmux.c HakiosBaseband.cpp hakios_nx789j_modem.c policy96.inc gate96.inc newinc/sys/hakios_bb_*.h >src96.sum
tar czf out96.tgz perf96-kernel perf96.filelist perf96.json *.o *.cpo cpu-tests.log radio-tests.log control.log build96.log calls96.log src96.sum host96.c extra96.log
