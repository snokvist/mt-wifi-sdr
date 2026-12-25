#!/bin/bash
# frequency meter (MT7996 layout) on the crystal and the bus; then with each divider at 80 MHz. TX off.
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr; R=81026008; M=80020100
down() { echo "--- down"; timeout 60 bash $E/tools/sdr-down.sh; echo "down rc $?"; }
bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
op() { echo "$1 $2 $3" > $D/phy || { echo "op $* failed"; exit 1; }; }
rd() { op $1 0 0; cut -d' ' -f2 $D/phy; }
meter() { # source 0..3
  op $M ffffffff 0; op $M 0 $(printf %x $(( $1<<28 | 1<<20 ))); op $M 0 8000000; op $M 0 800000
  for _ in 1 2 3 4 5; do v=$((16#$(rd $M))); [ $((v>>16&1)) = 1 ] && break; done
  printf ' src%d %08x count %5d = %7.2f MHz%s;' $1 $v $((v&65535)) $(awk -v c=$((v&65535)) 'BEGIN{print c*0.032768}') "$([ $((v>>16&1)) = 1 ] || echo ' NOT READY')"
  op $M ffffffff 0; }
all() { printf '%-12s' "$1"; for s in 0 1 2 3; do meter $s; done; echo; }
setdiv() { op $R $2 0; op $R $3 $4; op $R 0 $2; }
all rest; all rest
setdiv 0 200 1f800 5000; all "div0 80"; setdiv 0 200 1f800 2000
setdiv 1 20000 1f80000 500000; all "div1 80"; setdiv 1 20000 1f80000 200000
setdiv 2 100 fc 18; all "div2 80"; setdiv 2 100 fc 8
echo "reg $(rd $R) meter $(rd $M)"
for a in 88000200 88000210 88000214 88000218 8800040c 88000430 88000440 81021400 8102601c 80020110 8002e014 8002e018; do case $a in 8002e*) continue;; esac; echo "$a $(rd $a)"; done
