#!/bin/bash
# load.sh RXTEST OUTDIR MODE(rec|norec) RUNS PREFIX...   dry playback (tone off) with both 8812BUs receiving
R=$1 O=$2 M=$3 N=$4; shift 4
mkdir -p "${O:?}"; rm -f "${O:?}"/bus1.* "${O:?}"/bus8.*
P=()
for b in 1 8; do
  rec=(); [ $M = rec ] && rec=(--rec $O/bus$b --rec-format u64)
  g=(); [ $b = 1 ] && g=(--gapped)
  $R --pid 0xb812 --bus $b --port 1 "${g[@]}" --freq 5800000000 --rate 2 --gain 0 --seconds $((N*8+15)) "${rec[@]}" > $O/log$b 2>&1 & P+=($!)
done
for i in $(seq 300); do [ $(jobs -rp | wc -l) = 2 ] || break; [ $(grep -l '"streaming"' $O/log1 $O/log8 2>/dev/null | wc -l) = 2 ] && break; sleep 0.05; done
for b in 1 8; do grep -q '"streaming"' $O/log$b && echo "receiver on bus $b: streaming" || echo "receiver on bus $b: NOT STREAMING"; done
cd /home/snokvist/mt-wifi-sdr/evidence/2026-12-18-tx || exit 1
# CPU=quiet|busy: pin the feeder to that CPU, as quiet_cpu.py finds it with the receivers running
[ -n "${CPU:-}" ] && { read -r q b < <(python3 -I quiet_cpu.py); [ $CPU = quiet ] && c=$q || c=$b; echo "feeder on cpu $c ($CPU)"; set -- taskset -c $c "$@"; }
KEEP=1 "$@" python3 -I dplay_dry.py 7 $(yes 5 | head -$N); echo "rc $?"
kill -INT "${P[@]}" 2>/dev/null; wait "${P[@]}"; du -sh "$O"; rm -f "${O:?}"/bus1.* "${O:?}"/bus8.*
