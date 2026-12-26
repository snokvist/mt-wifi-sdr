#!/bin/bash
# The Radxa's side of session5.sh, as root: far8.sh dry|air. SDR mode up, "air": the carrier correction (TRANSMITS 1.4 s at 5745 MHz, owner's OK each time), then UP until ./finish exists or 150 s are over.
unset SDR_TX SDR_TX_FAST SDR_TX_MT7921; cd "$(dirname "$0")"; export PYTHONPATH=~/mt7921-sdr/py OPENBLAS_NUM_THREADS=1; T0=$(date '+%Y-%m-%d %H:%M:%S'); O=link5; rm -rf $O finish; mkdir $O
IF=$(for x in /sys/bus/usb/devices/*; do [ "$(cat $x/idVendor 2>/dev/null):$(cat $x/idProduct 2>/dev/null)" = 0bda:b812 ] && basename $x; done); BUS=$(cat /sys/bus/usb/devices/$IF/busnum); DRV=$(readlink -f /sys/bus/usb/devices/$IF/$IF:1.0/driver)
end() { pkill -TERM -x -f 'python3 far8.py .*' ; for i in 1 2 3 4 5 6 7 8; do fuser -s /dev/mt7921_sdr 2>/dev/null || break; sleep 1; done; [ -e /dev/mt7921_sdr ] && timeout 90 bash air/tools/sdr-down.sh; [ -d "$DRV" ] && echo $IF:1.0 > $DRV/bind; journalctl -k --since "$T0" -o short-precise --no-hostname | grep -iE 'mt79|sdr|pcie|AER|BUG|WARN' > $O/kernel.txt; chown -R snokvist: $O; systemctl start wsdr-node; echo "node $(systemctl is-active wsdr-node)"; echo JOB-END; }
trap end EXIT; systemctl stop wsdr-node; [ -d "$DRV" ] && echo $IF:1.0 > $DRV/unbind
if [ "$1" = air ]; then SDR_TX=1 SDR_TX_FAST=1 SDR_TX_MT7921=1 SDR_TX_MT7921_POWER=${POWER:-51} bash air/tools/sdr-up.sh || exit 1; : # no carrier correction on the MT7921: null21.py and null22.py both made its packets worse (2026-12-26, artifacts .../leak)
else SDR_TX_FAST=1 SDR_TX_MT7921_POWER=${POWER:-51} bash air/tools/sdr-up.sh || exit 1; fi
echo UP; for i in $(seq 300); do [ -e finish ] && break; sleep .5; done
