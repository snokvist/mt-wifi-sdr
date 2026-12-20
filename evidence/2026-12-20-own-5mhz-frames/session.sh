#!/usr/bin/env bash
# mt-wifi-sdr evidence, session.sh rates|rx|live|two prep|air|ctl : loads the test driver (built with driver/mt76-5mhz-frames.patch), sets the lowest power, runs the script, puts the stock driver back. Run as the user.
# air TRANSMITS at 5805 MHz (rates about 1 s, rx about 1.1 s from an 8812BU, live up to 60 s, with FAST=1 the rates from 9 Mb/s up, two up to 40 s, with RIST 33, with TELEM=1 32, from the MT7922 and an 8812BU): only with the owner's OK. Needs RXTEST, DEVOURER_BUILD, MT76 (folder with the modules), WORK (results), COORD (a lock program: COORD lock|unlock ADAPTER WHO; `true` without one).
set -u; WHAT=$1; MODE=$2; case $WHAT-$MODE in rates-prep|rates-air|rx-prep|rx-air|rx-ctl|live-prep|live-air|two-prep|two-air) ;; *) exit 2;; esac
B=$(cd "$(dirname "$0")" && pwd); O=$WORK/$WHAT-$MODE; M=$MT76; IF=wlp2s0; C=$COORD; DOWN=$B/../../tools/sdr-down.sh
$C lock 8812bu claude "MT7922 5 MHz frames, $WHAT, $([ $MODE = air ] && echo 'ON AIR 5805 MHz, owner-approved' || echo 'nothing sent'), ~1 min" || exit 1
quit() { echo "$1: nothing done"; $C unlock 8812bu claude; exit 1; }
[ -e /dev/mt7921_sdr ] && quit "SDR mode is up, not by me"; pgrep -x wsdr-studiod >/dev/null && quit "a studio backend runs"; [ "$(modinfo -F vermagic $M/mt7921e.ko | cut -d' ' -f1)" = "$(uname -r)" ] || quit "wrong kernel"
sudo rm -rf $O; mkdir -p $O; T=$(date '+%F %T'); echo "$MODE $(date +%T)"; sync
off() { # whatever happened: clock back, MAC transmitter off, interface down, module out; the stock driver then resets the card
	N=$(sudo sh -c 'ls /sys/kernel/debug/ieee80211/phy*/mt76/nb5' 2>/dev/null); [ -n "$N" ] && { echo 0 | sudo timeout 10 tee $N >/dev/null || echo "switching off again failed"; }
	sudo timeout 10 ip link set $IF down; sudo timeout 90 $DOWN 2>&1 | grep -v "undo\|stream stopped" ; }
bluetoothctl show | grep -q 'Powered: yes' && sudo touch /run/mt7922-bt-on; sudo rfkill block bluetooth; sleep 1; sudo rmmod btusb btmtk 2>/dev/null
trap 'echo interrupted' INT TERM
sudo rmmod mt7921e mt7921_common && sudo insmod $M/mt7921-common.ko && sudo insmod $M/mt7921e.ko; rc=1
for i in $(seq 60); do [ -e /sys/class/net/$IF ] && break; sleep 0.25; done
if [ -e /sys/class/net/$IF ] && sudo sh -c 'ls /sys/kernel/debug/ieee80211/phy*/mt76/nb5' >/dev/null; then
	nmcli device set $IF managed no; P=$(sudo sh -c 'ls -d /sys/kernel/debug/ieee80211/phy*/mt76'); echo 0 | sudo tee $P/runtime-pm >/dev/null; echo 0 | sudo tee $P/deep-sleep >/dev/null
	for i in $(seq 40); do nmcli -g GENERAL.STATE device show $IF | grep -q '^10 ' && break; sleep 0.1; done	# NetworkManager has let go (10: unmanaged)
	setup() { sudo ip link set $IF down && sudo iw dev $IF set type monitor && sudo ip link set $IF up && sudo iw dev $IF set freq 5805 HT20 && sudo iw dev $IF set txpower fixed 100; }
	for i in $(seq 10); do setup && break; sleep 0.3; done; sleep 0.5	# mBm; NOT 0: the driver takes 0 dBm as no limit (tx_power = 127)
	sudo cat $P/txpower_sku > $O/sku.txt; sed -n 1p $O/sku.txt; grep -A3 ' 6m ' $O/sku.txt
	iw dev $IF info | grep -E "type|channel|txpower"
	low=$(awk '/^OFDM \(tmac\)/{m=0; for(i=4;i<=NF;i++) if($i>m) m=$i; print (NF==11 && m>0 && m<=12) ? "yes" : "no"}' $O/sku.txt); echo "lowest power: $low"
	if [ "$low" = yes ] && iw dev $IF info | grep -q "type monitor" && iw dev $IF info | grep -q "5805 MHz), width: 20 MHz"; then
		for a in 820b00a0 83081000; do echo "$a 1" | sudo tee $P/mcu_rr >/dev/null; sudo timeout 10 cat $P/mcu_rr; done
		[ -z "$(sudo dmesg --since "$T" | grep -iE "mt7921e.*(timeout|timed out|reset|error)")" ] && { sudo timeout -s INT -k 5 100 env RXTEST=$RXTEST DEVOURER_BUILD=$DEVOURER_BUILD FREQ=${FREQ:-5805} FAST=${FAST:-0} COPIES=${COPIES:-0} TELEM=${TELEM:-0} ${RIST:+RIST=$RIST} python3 -I $B/$WHAT.py $MODE $O; rc=$?; }
	else echo "not in the mode wanted"; fi
else echo "the test driver did not come up"; fi
echo "rc $rc"; off
sudo dmesg --since "$T" | grep -E "nb5:|mt7921e.*(timeout|timed out|reset|error)|BUG|Call Trace" | sed 's/.*0000:02:00.0: //' | tail -20
timeout 30 bash -c "until nmcli -t -f DEVICE,STATE d | grep -q '^$IF:connected$'; do sleep 0.5; done" && echo wifi connected || echo "WIFI NOT CONNECTED"; bluetoothctl show | grep Powered
sudo chown -R $USER: $O; $C unlock 8812bu claude; date +%T; exit $rc
