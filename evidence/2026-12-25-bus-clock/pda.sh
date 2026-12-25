#!/bin/bash
E=${E:?a checkout of faf3024 with experiment.patch, built}; D=/sys/kernel/debug/mt7921_sdr
down() { echo "--- down"; timeout 60 bash $E/tools/sdr-down.sh; echo "down rc $?"; }
bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
t() { echo "## where $1 words $2 reps $3"; echo "$1 $2 $3" > $D/pdaphy || { echo FAILED; exit 1; }; }
t 0 32 0; t 0 32 0; t 0 48 0
t 1 32 0
echo "8308fc08 0 256 0" > $D/bench && echo "program answers: $(cat $D/bench)" || exit 1
t 1 32 0; t 1 48 0; t 1 48 1; t 1 32 1
for a in 8308fc00 8308fc08 8308fc20 8309fc20 830076fc 830077c0; do echo "$a 0 0" > $D/phy; cat $D/phy; done
