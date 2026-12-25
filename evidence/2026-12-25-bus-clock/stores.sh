#!/bin/bash
# timing of register stores, transmitter off. Always ends with sdr-down.
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr
down() { echo "--- down"; timeout 60 bash $E/tools/sdr-down.sh; echo "down rc $?"; }
bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
rd() { echo "$1 0 0" > $D/phy && cat $D/phy; }
echo "--- before"; for a in 8308fc00 8308fc08 8308fc20 8309fc00 8309fc08 8309fc20 830076c8; do rd $a; done
[ "$(rd 8308fc00 | cut -d' ' -f2)" ] || exit 1
V0=$(rd 8308fc08 | cut -d' ' -f2); V1=$(rd 8309fc08 | cut -d' ' -f2); F=$(rd 830076c8 | cut -d' ' -f2)
[ "$F" = 10000000 ] || { echo "filter word is $F, skipping it"; }
b() { # label, args, stores per loop
  for r in 1 2 3; do echo "$2" > $D/bench || { echo "$1: refused/failed"; return; }; c=$(cat $D/bench); printf '%-46s %s cycles/iter\n' "$1" "$(awk -v c=$c 'BEGIN{printf "%.2f",c/65536}')"; done; }
echo "--- bench"
b "store DC word ch0" "8308fc08 0 4096 $V0"
b "store+dsb DC word ch0" "8308fc08 2 4096 $V0"
b "load DC word ch0" "8308fc08 1 4096"
b "store DC word ch1" "8309fc08 0 4096 $V1"
b "store DMA dummy register 0x54000120" "54000120 0 4096 0"
b "store data RAM" "2043140 0 4096 0"
[ "$F" = 10000000 ] && b "store PHY filter word 0x830076c8" "830076c8 0 4096 $F"
b "pair DC0 + DC0" "8308fc08 11 4096 $V0 0 8308fc08 $V0"
b "pair DC0 + DC1" "8308fc08 11 4096 $V0 0 8309fc08 $V1"
[ "$F" = 10000000 ] && b "pair DC0 + filter word" "8308fc08 11 4096 $V0 0 830076c8 $F"
b "pair DC0 + DMA dummy" "8308fc08 11 4096 $V0 0 54000120 0"
b "pair DC0 + data RAM" "8308fc08 11 4096 $V0 0 2043140 0"
b "pair DMA dummy + DMA dummy" "54000120 11 4096 0 0 54000120 0"
b "store DC0 while PDA writes RAM" "8308fc08 0 4096 $V0 2044000"
b "store DMA dummy while PDA writes RAM" "54000120 0 4096 0 2044000"
echo "--- after"; for a in 8308fc00 8308fc08 8308fc20 8309fc00 8309fc08 8309fc20 830076c8; do rd $a; done
