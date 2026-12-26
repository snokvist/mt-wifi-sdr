#!/bin/bash
# exit 0 only if the other receiver program is closed and 5845, 5700 and 5745 MHz are quiet; listens only
C=$HOME/dev/wifi-sdr/tools/coord.sh; W=SCRATCH/who.py; T=$(mktemp)
pgrep -ax 'OTHER_PROGRAM' && { echo "the other receiver program runs: nothing sent"; exit 1; }
$C lock 8812bu claude "is the band free?" >/dev/null || { echo "receiver in use: nothing sent"; exit 1; }
timeout 60 python3 $W 5845 5700 5825 5745 > $T; $C unlock 8812bu claude >/dev/null
for f in 5845 5700 5825 5745; do V=$(sed -n "s/^$f MHz: level median \(-[0-9]*\),.*/\1/p" $T); [ -n "$V" ] && [ "$V" -lt -38 ] || { echo "$f MHz is not quiet ($V): nothing sent"; exit 1; }; done
pgrep -x 'OTHER_PROGRAM' >/dev/null && exit 1; echo "$(date +%T) band quiet, the other receiver program closed"
