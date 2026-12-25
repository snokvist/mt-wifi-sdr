#!/bin/bash
# Bus divider 0x81026004 [7:2] ABOVE the vendor's 160 MHz: raise.sh D SOAK_SECONDS. 960 / (D + 2) MHz. TX off.
# Owner's OK 2026-12-25 for D = 3 (192 MHz) and, if stable, D = 2 (240 MHz). Nothing else is accepted.
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr; R=81026004; M=80020100
N=$1; SOAK=$2; case $N in 2|3) ;; *) echo "D must be 3 or 2"; exit 1;; esac
T0=$(date '+%Y-%m-%d %H:%M:%S')
down() { trap - EXIT; [ -e $D/phy ] && { echo "$R fc 10" > $D/phy && echo "back to D=4: $(rd $R)" || echo "SETTING D=4 BACK FAILED"; }
  echo "--- down"; sync; timeout 90 bash $E/tools/sdr-down.sh; echo "down rc $?"
  echo "--- kernel log"; journalctl -k --since "$T0" -o cat | grep -iE 'sdr: (pda|undo)|mt79|pcie|AER|timeout|error' | tail -60; sync; }
op() { echo "$1 $2 $3" > $D/phy || { echo "op $* failed"; exit 1; }; }
rd() { op $1 0 0; cut -d' ' -f2 $D/phy; }
b() { echo "$1" > $D/bench || { echo "bench $1 failed" >&2; echo 0; return; }; cat $D/bench; }
meas() {
  echo 1 > $D/probe || exit 1; f=$(cut -d' ' -f4 $D/probe)
  set -- "$1" $f $(b "8308fc08 0 4096 0") $(b "8308fc08 1 4096") $(b "54000120 0 4096 0") $(b "403c00 0 4096 0") $(b "403c00 1 4096") $(b "89020068 1 4096") $(b "2043140 0 4096 0")
  python3 -I -c '
import sys
n,f=sys.argv[1],int(sys.argv[2],16)/1e5
print("%-18s cpu %6.2f MHz | ns: PHY store %6.1f load %6.1f | DMA reg store %5.1f | SYSRAM store %5.1f load %5.1f | TIMER load %5.1f | data RAM %4.1f"%((n,f)+tuple(int(x)/65536/f*1000 for x in sys.argv[3:])))' "$@"; sync; }
meter() { op $M ffffffff 0; op $M 0 $(printf %x $(( $1<<28 | 1<<20 ))); op $M 0 8000000; op $M 0 800000
  for _ in 1 2 3 4 5; do v=$((16#$(rd $M))); [ $((v>>16&1)) = 1 ] && break; done
  printf ' src%d count %5d = %7.2f MHz%s\n' $1 $((v&65535)) $(awk -v c=$((v&65535)) 'BEGIN{print c*0.032768}') "$([ $((v>>16&1)) = 1 ] || echo ' NOT READY')"
  op $M ffffffff 0; sync; }
dma() { echo "1 48 1" > $D/pdaphy || { echo "pdaphy failed"; exit 1; }; echo "1 32 1" > $D/pdaphy || { echo "pdaphy failed"; exit 1; }; }

bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
v=$(rd $R); [ "$(( (16#$v >> 2) & 63 ))" = 4 ] || { echo "unexpected $v"; exit 1; }
meas "D=4"; meter 0; meter 1; dma
echo ">>> setting D=$N ($((960/(N+2))) MHz)"; sync
op $R fc $(printf %x $((N<<2))); echo "reg $(rd $R)"; sync
meter 0; meter 1; meas "D=$N"; dma
end=$((SECONDS+SOAK)); n=0
while [ $SECONDS -lt $end ]; do dma; n=$((n+1)); done
echo "soak ${SOAK}s: $n rounds of 2 checked DMA writes"; meas "D=$N after soak"; meter 0
op $R fc 10; echo "<<< reg $(rd $R)"; meas "D=4 again"; meter 0; dma
