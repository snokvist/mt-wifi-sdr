#!/bin/bash
# stream.sh SECONDS D:RATES[:LONG] ...: SDR mode up (without SDR_TX), stream.py, always down again
E=${E:?a checkout with stream.patch, built}; H=$(dirname "$(readlink -f "$0")"); T0=$(date '+%Y-%m-%d %H:%M:%S')
down() { trap - EXIT; echo "--- down"; timeout 90 bash $E/tools/sdr-down.sh; echo "down rc $?"; echo "--- kernel log, without the streams' own lines"
  journalctl -k --since "$T0" -o cat | grep -iE 'mt79|pcie|AER' | grep -vE 'tx stream (started|stopped)' | sort | uniq -c; sync; }
unset SDR_TX; bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
timeout ${LIMIT:-150} python3 -I $H/stream.py $E/tools "$@"; echo "stream.py rc $?"
