#!/bin/bash
# run.sh LONG_SECONDS [fast]: as root, from the checkout's root, the driver built. Both modes, then a look at the receiver; always back to Wi-Fi.
unset SDR_TX; H=$(dirname "$0"); T0=$(date '+%Y-%m-%d %H:%M:%S'); trap 'timeout 90 bash tools/sdr-down.sh; echo "down rc $?"' EXIT
one() { echo "--- $1"; env $1 bash tools/sdr-up.sh || exit 1; python3 -I "$H/check.py" "$PWD/tools" "$2" || RC=1; timeout 60 python3 -I tools/sdr_check.py 2>&1 | tail -${3:-6}; }
[ "${2:-}" = fast ] || { one SDR_TX_FAST=0 "${1:-60}"; timeout 90 bash tools/sdr-down.sh; sleep 2; }; one SDR_TX_FAST=1 "${1:-60}"
echo "--- kernel log, problems only"; journalctl -k --since "$T0" -o cat | grep -iE 'mt79|pcie|AER' | grep -vE 'tx stream (started|stopped)|band state|ASIC|Version|renamed|program running|sdr: up|PDA 0' | sort | uniq -c
exit ${RC:-0}
