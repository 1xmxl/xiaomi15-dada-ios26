set -eu
cd /mnt/ios26-build/dada-port97b
python3 tests.py
mkdir -p replay
cp ../dada-port97/{test97.py,test_cpu.py,policy96.inc,daily97.inc,hakios_dada_cpu.c} replay/
cp -r ../dada-port97/samples replay/
cp hakios_nx789j_modem.c redwood_adsp.c hakios_dada_touch.c replay/
cd replay
python3 test97.py
python3 test_cpu.py
cd ../../dada-port97a
python3 icon_test.py
clang-21 -O2 -Wall -Werror icons.cpp -o icons
./icons

