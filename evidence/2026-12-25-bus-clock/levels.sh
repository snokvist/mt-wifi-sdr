#!/bin/bash
# each bus divider to 80 MHz and back (vendor levels P0 -> P2), transmitter off
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr; R=81026008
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
setdiv() { op $R $2 0; op $R $3 $4; op $R 0 $2; }   # name en mask field
[ "$(rd $R)" = 04222309 ] || { echo "unexpected $(rd $R)"; exit 1; }
meas "160/160/160"; meas "160/160/160 again"
setdiv 0 200 1f800 5000;     echo "reg $(rd $R)"; meas "div0 80"
setdiv 0 200 1f800 2000;     meas "back"
setdiv 1 20000 1f80000 500000; echo "reg $(rd $R)"; meas "div1 80"
setdiv 1 20000 1f80000 200000; meas "back"
setdiv 2 100 fc 18;          echo "reg $(rd $R)"; meas "div2 80"
setdiv 2 100 fc 8;           echo "reg $(rd $R)"; meas "back"
