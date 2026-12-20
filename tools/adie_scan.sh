#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Read both A-die banks per channel with the vendor firmware running (monitor mode), for the band tables.
#   tools/adie_scan.sh OUTDIR [MHZ...]      (run as root; needs mt7921-common built with
#                                            driver/mt76-adie-read.patch and loaded with sdr=0)
# Default channels: 2.4 GHz 1..13, 5 GHz 36..177, 6 GHz 1..93. Two reads per channel (NAME.a, NAME.b)
# show which registers move on their own. Wi-Fi is off while it runs; managed mode is restored at the end.
# PHY="ADDR:COUNT ..." also dumps those MCU-bus ranges (driver/mt76-adie-read.patch's mcu_rr) to NAME.phy.a/.b.
set -uo pipefail
out=${1:?usage: adie_scan.sh OUTDIR [MHZ...]}; shift
mkdir -p "$out"
ifc=${IFC:-wlp2s0}	# the card's interface; sudo IFC=wlp3s0 tools/adie_scan.sh ...
dbg=/sys/kernel/debug/ieee80211/$(cat "/sys/class/net/$ifc/phy80211/name")/mt76
[ -r "$dbg/adie" ] || { echo "no $dbg/adie: load the readback build"; exit 1; }
echo 0 > "$dbg/runtime-pm"; echo 0 > "$dbg/deep-sleep"	# else each register read takes 2x as long

if [ $# -eq 0 ]; then
	set -- $(seq 2412 5 2472) $(seq 5180 20 5320) $(seq 5500 20 5720) $(seq 5745 20 5885) \
		$(seq 5955 20 6415)
fi

restore() {
	ip link set "$ifc" down
	iw dev "$ifc" set type managed
	ip link set "$ifc" up
	command -v nmcli >/dev/null && nmcli device set "$ifc" managed yes
}
trap restore EXIT

command -v nmcli >/dev/null && nmcli device set "$ifc" managed no
ip link set "$ifc" down
iw dev "$ifc" set type monitor || exit 1
ip link set "$ifc" up

for f in "$@"; do
	if ! iw dev "$ifc" set freq "$f" HT20 2>"$out/$f.err"; then
		echo "$f: refused ($(cat "$out/$f.err"))"; continue
	fi
	rm -f "$out/$f.err"
	sleep 0.3
	cat "$dbg/adie" > "$out/$f.a"
	cat "$dbg/adie" > "$out/$f.b"
	for x in a b; do
		for r in ${PHY:-}; do echo "${r%%:*} ${r##*:}" > "$dbg/mcu_rr"; cat "$dbg/mcu_rr"; done > "$out/$f.phy.$x"
	done
	[ -n "${PHY:-}" ] || rm -f "$out/$f.phy.a" "$out/$f.phy.b"
	echo "$f: $(iw dev "$ifc" info | awk '/channel/ {print $2, $3, $4}' | tr -d '(),') $(cmp -s "$out/$f.a" "$out/$f.b" && echo stable || echo "$(diff "$out/$f.a" "$out/$f.b" | grep -c '^<') moved")"
done
