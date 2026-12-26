#!/bin/bash
# own_noise.sh dry|air OUTDIR
L=$HOME/.cache/mt-tx/modem/link; C=$HOME/dev/wifi-sdr/tools/coord.sh; cd $HOME/.cache/mt-tx/mt7921air; [ -e /dev/mt7921_sdr ] && exit 1
if [ $1 = air ]; then bash $L/quiet.sh || exit 1; V=SDR_TX=1; D=0; echo "- $(date '+%F %T') ON AIR own_noise.py: this PC, 5825 MHz, lowest strength, 6 x 0.5 s, listening at 5745 (its own interference)" >> $HOME/dev/netgear/notes/mt7922-dma-tx.md; else V=; D=1; fi
$C lock 8812bu claude "own noise, $1" || exit 1; trap '$C unlock 8812bu claude' EXIT
sudo bash -c "trap 'timeout 60 bash tools/sdr-down.sh | tail -2' EXIT; $V SDR_TX_FAST=1 bash tools/sdr-up.sh && DRY=$D timeout 80 python3 -I $L/own_noise.py $2; echo own_noise rc \$?"
sudo chown -R $(id -u):$(id -g) $2
