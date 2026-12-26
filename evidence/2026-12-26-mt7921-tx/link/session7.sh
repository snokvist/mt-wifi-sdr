#!/bin/bash
# session7.sh dry|air OUTDIR SECS STEP ...    air TRANSMITS: the Radxa's MT7921 1.4 s of calibration and SECS at each strength STEP at 5745 MHz, then this PC 1.4 s of calibration and SECS at 5825 MHz. Needs the owner's OK each time
set -u; W=$1; O=$2; SECS=$3; shift 3; M=$HOME/.cache/mt-tx/modem; C=$HOME/dev/wifi-sdr/tools/coord.sh; RX=$HOME/dev/wifi-sdr/build/wsdr_rxtest; S=$HOME/.cache/mt-tx/radxa; R="ssh $(cat $S/sshopts) RADXA"; LOG='~/mt7921-tx/far7sh.log'
[ ! -e $O ] && mkdir $O && ! pgrep -x 'wsdr_rxtest|rxdemo|OTHER_PROGRAM' >/dev/null && [ ! -e /dev/mt7921_sdr ] || { echo "preflight failed"; exit 1; }
$C lock 8812bu claude "strength and modulation test, $W" || exit 1
ours() { $C locks | grep 8812bu | grep -q 'strength and modulation' && ! pgrep -x 'OTHER_PROGRAM' >/dev/null || { echo "the receiver is no longer ours, or the other receiver program runs: stopping"; exit 1; }; }
until_() { for i in $(seq $2); do $R "grep -qE '$1|JOB-END' $LOG" 2>/dev/null && break; sleep 1; done; $R "grep -qE '$1' $LOG" 2>/dev/null; }
fin() { sudo pkill -TERM -x rxdemo; $R 'touch ~/mt7921-tx/finish' 2>/dev/null; until_ JOB-END 40; $R "grep -v rfkill $LOG" 2>/dev/null | sed 's/^/radxa: /' > $O/far-session.txt; cat $O/far-session.txt | cut -c1-420; scp -q -r $(cat $S/sshopts) 'RADXA:mt7921-tx/link7/*' $O/far/ 2>/dev/null; $C unlock 8812bu claude; }
mkdir $O/far; trap fin EXIT
$R "cd ~/mt7921-tx && rm -f far7sh.log && (setsid sudo bash far7.sh $W $SECS $* > far7sh.log 2>&1 < /dev/null &)" 2>/dev/null; until_ '^UP' 95 || { echo "the Radxa is not ready"; exit 1; }
sudo env DEVOURER_PID=0xb812 DEVOURER_USB_BUS=2 DEVOURER_USB_PORT=1 DEVOURER_CHANNEL=149 DEVOURER_NB_BW=5 DEVOURER_STREAM_OUT=1 DEVOURER_RX_KEEP_CORRUPTED=1 DEVOURER_RX_DUMP_ALL=1 $M/devourer-cfo/build/rxdemo > $O/chip.log 2>&1 &
for i in $(seq 40); do grep -q 'entering RX loop' $O/chip.log && break; sleep .25; done; ours; $R 'touch ~/mt7921-tx/start7' 2>/dev/null; echo "$(date +%T) the Radxa sends, $W"
until_ '^FAR7' 200; sudo pkill -TERM -x rxdemo; $R "grep -q '^FAR7 0' $LOG" 2>/dev/null || { echo "the Radxa's part failed: this PC sends nothing"; exit 1; }
[ "${NEAR:-1}" = 1 ] || { echo 'only the Radxa this time'; exit 0; }
until_ '^ready' 25 || { echo "the Radxa's receiver is not ready"; exit 1; }
ours; cd $HOME/.cache/mt-tx/margin; if [ $W = air ]; then V="SDR_TX=1"; PRE="timeout 25 python3 -I tools/tx_null.py $RX 2 --mhz 5825 --dir $HOME/.cache"; else V=; PRE=true; fi
sudo bash -c "unset SDR_TX; trap 'timeout 60 bash tools/sdr-down.sh | tail -2; echo down rc \$?' EXIT; $V SDR_TX_FAST=1 bash tools/sdr-up.sh && $PRE && { timeout 40 python3 -I $M/link/near7.py $HOME/.cache/mt-tx/margin/tools $SECS -20 $W; echo near7 rc \$?; }" 2>&1 | tee $O/session.txt
sudo chown -R $(id -u):$(id -g) $O
