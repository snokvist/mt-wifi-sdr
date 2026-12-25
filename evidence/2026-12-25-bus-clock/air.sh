#!/bin/bash
# air.sh COMMAND: SDR mode up (SDR_TX as in the environment), COMMAND, always down again
E=${E:?a checkout with stream.patch, built}; T0=$(date '+%Y-%m-%d %H:%M:%S')
down() { trap - EXIT; echo "--- down"; timeout 90 bash $E/tools/sdr-down.sh; echo "down rc $?"; echo "--- kernel log, problems only"
  journalctl -k --since "$T0" -o cat | grep -iE 'mt79|pcie|AER' | grep -vE 'tx stream (started|stopped)|band state|ASIC|Version|renamed|program running|sdr: up|PDA 0' | sort | uniq -c; sync; }
bash $E/tools/sdr-up.sh || { down; exit 1; }
trap down EXIT
timeout ${LIMIT:-120} bash -c "$1"; echo "command rc $?"
