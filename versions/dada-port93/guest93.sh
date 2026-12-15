#!/bin/bash
set -eu
export TMPDIR=$PWD DADA_XNU_CLANG=/usr/bin/clang-21; python3 build93.py >build93.log 2>&1 || { head -c 660 build93.log;exit 1; };tail -1 build93.log
python3 flags93.py >flags93.log
python3 checkGPU.py >gpu93.log
export TMPDIR=$PWD
python3 slots93.py >slots93.log 2>&1 || { head -c 500 slots93.log;exit 1; }
python3 proof89.py >gov93.log
python3 wait90.py;for cc in clang++ g++;do "$cc" -std=c++17 -fsanitize=address,undefined -no-pie wait90.cpp -o wait93;./wait93;done >wait93.log
python3 testrows.py
for cc in clang++ g++;do "$cc" -std=c++17 -O1 -fsanitize=address,undefined -no-pie rows92.cpp -o rows92;./rows92;done >rows93.log
cat rows93.log
python3 -u tests90.py >tests93.log 2>&1 || { tail -c 380 tests93.log; exit 1; }; tail -1 tests93.log
python3 -u verify93.py >verify93.log 2>&1 || { tail -c 670 verify93.log;exit 1; }; tail -6 verify93.log
