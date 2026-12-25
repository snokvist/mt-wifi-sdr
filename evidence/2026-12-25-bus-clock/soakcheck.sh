#!/bin/bash
# soakcheck.sh SINCE: tally every checked DMA write in the kernel log since then
journalctl -k --since "$1" -o cat | grep 'sdr: pda' | sed -E 's/.*sdr: //; s/ 0:[0-9a-f]+//g' | sed -E 's/ [0-9]+:182a//' | sort | uniq -c | sort -rn | head -40
echo "--- anything else from the driver or PCIe:"; journalctl -k --since "$1" -o cat | grep -iE 'mt79|pcie|AER' | grep -v 'sdr: pda' | sort | uniq -c
