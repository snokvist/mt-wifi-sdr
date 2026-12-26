#!/bin/bash
# SECS=30 session6.sh dry|air OUTDIR      air TRANSMITS on both computers: 1.4 s of calibration each and SECS of link. Needs the owner's OK each time
set -u; : $SECS $ALONE $PER $POWER $MCS; O=$2; M=$HOME/.cache/mt-tx/modem; C=$HOME/dev/wifi-sdr/tools/coord.sh; RX=$HOME/dev/wifi-sdr/build/wsdr_rxtest; S=$HOME/.cache/mt-tx/radxa; R="ssh $(cat $S/sshopts) USER@RADXA"
[ ! -e $O ] && mkdir $O && ! pgrep -x 'wsdr_rxtest|rxdemo' >/dev/null && [ ! -e /dev/mt7921_sdr ] || { echo "preflight failed"; exit 1; }
$C lock 8812bu claude "two-way link, $1" || exit 1
fin() { $R 'touch ~/mt7921-tx/finish' 2>/dev/null; for i in $(seq 40); do $R 'grep -q JOB-END ~/mt7921-tx/far5sh.log' 2>/dev/null && break; sleep 1; done; $R 'cat ~/mt7921-tx/far5sh.log' 2>/dev/null | tail -5 | sed 's/^/radxa: /'; scp -q $(cat $S/sshopts) 'USER@RADXA:mt7921-tx/link5/*.*' $O/far/ 2>/dev/null; $C unlock 8812bu claude; }
mkdir $O/far; trap fin EXIT
$R "cd ~/mt7921-tx && rm -f far5sh.log && (setsid sudo env POWER=$POWER bash far8.sh $1 > far5sh.log 2>&1 < /dev/null &); for i in \$(seq 95); do grep -qE '^UP|JOB-END' far5sh.log 2>/dev/null && break; sleep 1; done; grep -v rfkill far5sh.log" 2>/dev/null | sed 's/^/radxa: /' | tee $O/far-session.txt
grep -q 'radxa: UP' $O/far-session.txt || { echo "the Radxa is not ready"; exit 1; }
. $M/env.sh; ME="PYTHONPATH=$PYTHONPATH|LD_LIBRARY_PATH=$LD_LIBRARY_PATH"; unset PYTHONPATH LD_LIBRARY_PATH; cd $HOME/.cache/mt-tx/mt7921air
if [ $1 = air ]; then V="SDR_TX=1"; PRE="timeout 25 python3 -I tools/tx_null.py $RX 2 --mhz 5825 --dir $HOME/.cache"; D=0; else V=; PRE=true; D=1; fi
sudo bash -c "unset SDR_TX DRY; trap 'timeout 60 bash tools/sdr-down.sh | tail -2; echo down rc \$?' EXIT; $V SDR_TX_FAST=1 bash tools/sdr-up.sh && $PRE && { PER=$PER POWER=$POWER MCS=$MCS RMCS=${RMCS:-qam34} SPOIL=${SPOIL:-0} SECS=$SECS ALONE=$ALONE LEVELS="${LEVELS-}" DRY=$D MODEM_ENV='$ME' timeout $((SECS + ALONE + 80)) python3 -I $M/link/link8.py $O; echo link rc \$?; }" 2>&1 | tee $O/session.txt
sudo chown -R $(id -u):$(id -g) $O
