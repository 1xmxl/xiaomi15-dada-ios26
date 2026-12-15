set -eu
cd /mnt/ios26-build/dada-port97a
python3 icon_test.py
clang-21 -Wall -Werror -O2 icons.cpp -o icons
./icons
gcc -x c++ -O2 -fsanitize=address,undefined -no-pie -fno-sanitize-recover=all icons.cpp -o iconsgcc
./iconsgcc
clang-21 -Wall -Werror -O2 delay.c -o delay
./delay
echo PASS delay 14
mkdir -p replay
cp ../dada-port97/{test97.py,redwood_adsp.c,test_cpu.py,policy96.inc,daily97.inc,hakios_dada_touch.c,hakios_dada_cpu.c} replay/
cp -r ../dada-port97/samples replay/
cp hakios_nx789j_modem.c replay/
cd replay
python3 test97.py
python3 test_cpu.py
