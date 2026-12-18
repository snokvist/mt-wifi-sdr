#!/bin/bash
# load.sh RXTEST OUTDIR MODE(rec|norec) RUNS PREFIX...   dry playback (tone off) with both 8812BUs receiving
R=$1 O=$2 M=$3 N=$4; shift 4
mkdir -p $O; rm -f $O/bus*
P=()
for b in 1 8; do
  rec=(); [ $M = rec ] && rec=(--rec $O/bus$b --rec-format u64)
  g=(); [ $b = 1 ] && g=(--gapped)
  $R --pid 0xb812 --bus $b --port 1 "${g[@]}" --freq 5800000000 --rate 2 --gain 0 --seconds $((N*8+15)) "${rec[@]}" > $O/log$b 2>&1 & P+=($!)
done
for i in $(seq 300); do [ $(grep -l '"streaming"' $O/log1 $O/log8 2>/dev/null | wc -l) = 2 ] && break; sleep 0.05; done
grep -c '"streaming"' $O/log1 $O/log8
cd /home/snokvist/mt-wifi-sdr/evidence/2026-12-18-tx
KEEP=1 "$@" python3 -I dplay_dry.py 7 $(yes 5 | head -$N); echo "rc $?"
kill -INT "${P[@]}" 2>/dev/null; wait "${P[@]}"; du -sh $O; rm -f $O/bus*
