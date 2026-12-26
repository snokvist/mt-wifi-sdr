#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 unstablerobotgf
# Switch the MT7922 from WiFi to SDR mode: Bluetooth off, mt7921e reloaded with sdr=1.
#   tools/sdr-up.sh [MODULE_DIR]     (default: build/mt76/mt7921; run as root)
# SDR_TX=1 in the environment also allows transmitting, single bursts or a stream (owner-approved tests only; channels: tools/sdr_tx.py).
# SDR_TX_FAST=1 as well: the chip's bus overclocked to 320 MHz while transmitting, for a cleaner signal and up to 7.53 MS/s (MT7922, experimental; MT7921: 160 MHz, 5.85 MS/s).
# SDR_TX_MT7921=1 as well: an MT7921 may transmit too, at the lowest strength unless SDR_TX_MT7921_POWER (0 to 80, 0.12 dB each) allows more.
# /dev/mt7921_sdr appears once the radio is up. tools/sdr-down.sh undoes it.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
mods=${1:-$here/build/mt76/mt7921}

grep -qs Y /sys/module/mt7921_common/parameters/sdr && { echo "already in SDR mode, or a start that failed: run tools/sdr-down.sh first"; exit 1; }	# the card's address and Bluetooth's state are known only before

want=$(uname -r)
for ko in mt7921-common.ko mt7921e.ko; do
	have=$(modinfo -F vermagic "$mods/$ko" 2>/dev/null | cut -d' ' -f1)
	[ "$have" = "$want" ] || { echo "$mods/$ko is for '$have', running $want: rebuild"; exit 1; }
done

# Bluetooth shares the connectivity subsystem (TOP, CONN_INFRA) with WiFi: keep it out of the way.
bluetoothctl show 2>/dev/null | grep -q 'Powered: yes' && touch /run/mt7922-bt-on	# for sdr-down.sh
rfkill block bluetooth; sleep 1
rmmod btusb btmtk 2>/dev/null; sleep 1
if lsmod | grep -q '^btusb '; then echo "btusb still loaded"; exit 1; fi

mac=	# the card's permanent address, so programs can tell cards apart in SDR mode
for n in /sys/bus/pci/drivers/mt7921e/*/net/*; do
	[ -e "$n/address" ] || continue
	mac=$(ip link show dev "${n##*/}" | sed -n 's/.*permaddr \([0-9a-f:]*\).*/\1/p')
	mac=${mac:-$(cat "$n/address")}
	break
done
rmmod mt7921e mt7921_common || exit 1	# not modprobe -r: keep mt76 and mt792x-lib loaded
insmod "$mods/mt7921-common.ko" sdr=1 || exit 1
insmod "$mods/mt7921e.ko" ${mac:+sdr_mac=$mac} $([ "${SDR_TX:-}" = 1 ] && echo sdr_tx=1) $([ "${SDR_TX_FAST:-}" = 1 ] && echo sdr_tx_fast=1) $([ "${SDR_TX_MT7921:-}" = 1 ] && echo sdr_tx_mt7921=1) ${SDR_TX_MT7921_POWER:+sdr_tx_mt7921_power=$SDR_TX_MT7921_POWER} || exit 1	# SDR_TX=1: allow transmitting (MT7921_SDR_TX, TX_START)
for _ in $(seq 60); do [ -e /dev/mt7921_sdr ] && break; sleep 0.5; done
if [ -e /dev/mt7921_sdr ]; then
	echo "SDR up: /dev/mt7921_sdr"
else
	echo "no /dev/mt7921_sdr; last driver messages:"
	dmesg | grep 'sdr:' | tail -8
	exit 1
fi
