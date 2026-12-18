#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 unstablerobotgf
# Back to WiFi: unloading mt7921e replays the undo log, then the stock driver and Bluetooth return.
#   tools/sdr-down.sh      (run as root, with no program holding /dev/mt7921_sdr open)
set -uo pipefail

wifi_if() {
	for n in /sys/class/net/*; do
		[ "$(basename "$(readlink -f "$n/device/driver" 2>/dev/null)")" = mt7921e ] &&
			{ basename "$n"; return 0; }
	done
	return 1
}

rmmod mt7921e mt7921_common || { echo "rmmod failed (is /dev/mt7921_sdr still open?)"; exit 1; }
dmesg | grep -E 'sdr: (undo|stream stopped)' | tail -2 | sed -E 's/^.*sdr: //'
modprobe mt7921e
for _ in $(seq 60); do wifi_if >/dev/null && break; sleep 0.5; done
ret=0
if ifc=$(wifi_if); then
	echo "WiFi back: $ifc"
	command -v nmcli >/dev/null && nmcli device set "$ifc" managed yes
else
	echo "WiFi interface did not come back; see dmesg (don't run sdr-up.sh now)"
	ret=1
fi
modprobe btusb
rfkill unblock bluetooth
if [ -e /run/mt7922-bt-on ]; then	# it was on before sdr-up.sh; bluetoothd doesn't always switch it back on
	for _ in $(seq 20); do
		bluetoothctl show 2>/dev/null | grep -q 'Powered: yes' && break
		sleep 0.5; bluetoothctl power on >/dev/null 2>&1
	done
	rm -f /run/mt7922-bt-on
fi
exit $ret
