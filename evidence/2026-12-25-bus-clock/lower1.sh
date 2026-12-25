#!/bin/bash
# 0x81026004 [7:2] = bus divider? 960 / (D + 2) MHz, only downwards. TX off.
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr; R=81026004; M=80020100
down() { echo "--- down"; timeout 60 bash $E/tools/sdr-down.sh; echo "down rc $?"; }
bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
op() { echo "$1 $2 $3" > $D/phy || { echo "op $* failed"; exit 1; }; }
rd() { op $1 0 0; cut -d' ' -f2 $D/phy; }
b() { echo "$1" > $D/bench || { echo "bench $1 failed"; exit 1; }; cat $D/bench; }
meas() {
  echo 1 > $D/probe || exit 1; f=$(cut -d' ' -f4 $D/probe)
  set -- "$1" $f $(b "8308fc08 0 4096 0") $(b "8308fc08 1 4096") $(b "54000120 0 4096 0") $(b "403c00 0 4096 0") $(b "403c00 1 4096") $(b "89020068 1 4096") $(b "2043140 0 4096 0")
  python3 -I -c '
import sys
n,f=sys.argv[1],int(sys.argv[2],16)/1e5
print("%-26s cpu %6.2f MHz | ns: PHY store %6.1f load %6.1f | DMA reg store %5.1f | SYSRAM store %5.1f load %5.1f | TIMER load %5.1f | data RAM %4.1f"%((n,f)+tuple(int(x)/65536/f*1000 for x in sys.argv[3:])))' "$@"; }
meter() { # source 0..3
  op $M ffffffff 0; op $M 0 $(printf %x $(( $1<<28 | 1<<20 ))); op $M 0 8000000; op $M 0 800000
  for _ in 1 2 3 4 5; do v=$((16#$(rd $M))); [ $((v>>16&1)) = 1 ] && break; done
  printf ' src%d %08x count %5d = %7.2f MHz%s;' $1 $v $((v&65535)) $(awk -v c=$((v&65535)) 'BEGIN{print c*0.032768}') "$([ $((v>>16&1)) = 1 ] || echo ' NOT READY')"
  op $M ffffffff 0; }

step() { meas "$1"; meter 0; echo; }
[ "$(( (16#$(rd $R) >> 2) & 63 ))" = 4 ] || { echo "unexpected $(rd $R)"; exit 1; }
echo "reg $(rd $R)"; step "D=4 (160 expected)"
op $R 0 4;      echo "reg $(rd $R)"; step "D=5 (137)"
op $R 4 0;      step "back"
op $R fc 28;    echo "reg $(rd $R)"; step "D=10 (80)"
op $R fc 10;    echo "reg $(rd $R)"; step "back"
