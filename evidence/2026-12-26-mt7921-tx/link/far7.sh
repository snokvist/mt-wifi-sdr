#!/bin/bash
# The Radxa's side of session7.sh, as root: far7.sh dry|air. SDR mode up, "air": the carrier correction (TRANSMITS 1.4 s at 5745 MHz, owner's OK each time), then UP; at ./start7 far7.py (TRANSMITS SECS at each STEP); then only the receiver at 5825 MHz until ./finish or 150 s are over.   far7.sh dry|air SECS STEP ...
unset SDR_TX SDR_TX_FAST SDR_TX_MT7921; cd "$(dirname "$0")"; export PYTHONPATH=~/mt7921-sdr/py OPENBLAS_NUM_THREADS=1; T0=$(date '+%Y-%m-%d %H:%M:%S'); O=link7; rm -rf $O finish start7; mkdir $O
IF=$(for x in /sys/bus/usb/devices/*; do [ "$(cat $x/idVendor 2>/dev/null):$(cat $x/idProduct 2>/dev/null)" = 0bda:b812 ] && basename $x; done); BUS=$(cat /sys/bus/usb/devices/$IF/busnum); DRV=$(readlink -f /sys/bus/usb/devices/$IF/$IF:1.0/driver)
end() { pkill -TERM -x -f "python3 (-I )?(far7|rx4).py .*" ; for i in 1 2 3 4 5 6 7 8; do fuser -s /dev/mt7921_sdr 2>/dev/null || break; sleep 1; done; [ -e /dev/mt7921_sdr ] && timeout 90 bash air/tools/sdr-down.sh; [ -d "$DRV" ] && echo $IF:1.0 > $DRV/bind; journalctl -k --since "$T0" -o short-precise --no-hostname | grep -iE 'mt79|sdr|pcie|AER|BUG|WARN' > $O/kernel.txt; chown -R snokvist: $O; systemctl start wsdr-node; echo "node $(systemctl is-active wsdr-node)"; echo JOB-END; }
trap end EXIT; systemctl stop wsdr-node; [ -d "$DRV" ] && echo $IF:1.0 > $DRV/unbind
M=$1; SECS=$2; shift 2; MAX=0; for s; do s=${s%%:*}; [ $s -gt $MAX ] && MAX=$s; done
if [ $M = air ]; then SDR_TX=1 SDR_TX_FAST=1 SDR_TX_MT7921=1 SDR_TX_MT7921_POWER=$MAX bash air/tools/sdr-up.sh || exit 1; [ -e nonull ] || timeout 60 python3 null22.py air/tools ./wsdr_rxtest $BUS 5745 $O; r=$?; [ $r = 0 ] || [ $r = 2 ] || exit 1
else SDR_TX_FAST=1 SDR_TX_MT7921_POWER=$MAX bash air/tools/sdr-up.sh || exit 1; fi
echo UP; for i in $(seq 80); do [ -e start7 ] && break; sleep .5; done; [ -e start7 ] || exit 1
timeout 200 python3 far7.py air/tools ./wsdr_rxtest $BUS $O $SECS 52 $M "$@"; r=$?; timeout 60 bash air/tools/sdr-down.sh | tail -1; echo "FAR7 $r"; [ $r = 0 ] || exit 1
(for i in $(seq 180); do [ -e finish ] && break; sleep .5; done) | python3 rx4.py 165 $O/b
