#!/usr/bin/env bash
# 78 words, vendor firmware, monitor mode (nothing transmitted), one at a time; stops at the first trouble; stock driver back at the end
set -uo pipefail
cd "$(dirname "$0")"; out=txregs.txt; : > $out
trap 'bash load.sh stock; chown snokvist: $out; sync; echo JOB-END' EXIT
bash load.sh readback || exit 1
dbg=$(ls -d /sys/kernel/debug/ieee80211/phy*/mt76 | head -1)
echo 0 > "$dbg/runtime-pm"; echo 0 > "$dbg/deep-sleep"
ip link set wlp3s0 down; iw dev wlp3s0 set type monitor; ip link set wlp3s0 up; iw dev wlp3s0 set freq 5745 HT20 || exit 1
n0=$(($(dmesg | wc -l) + 1))
rd() {
	local v; echo "reading $1" > last.txt; sync last.txt
	v=$(echo "$1 1" > "$dbg/mcu_rr" && timeout 10 cat "$dbg/mcu_rr") || { echo "$1 FAILED" | tee -a $out; exit 1; }
	echo "$v" | tee -a $out; sync $out
	dmesg | tail -n +"$n0" | grep -iE "mt7921e.*(timeout|timed out|reset|error)" && { echo "trouble after $1: stop" | tee -a $out; exit 1; }
	return 0
}
for pass in 1 2; do
	echo "# pass $pass, control first and last" | tee -a $out
	rd 83081000
	for a in 30 34 38 3c 40 44; do rd 8300d0$a; done
	for ((a = 0x830076bc; a <= 0x830077d8; a += 4)); do rd $(printf %08x $a); done
	rd 83081000
done
