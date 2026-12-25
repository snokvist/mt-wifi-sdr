# TRANSMITTER OFF (tx_dry, SDR mode without SDR_TX): the send tool end to end. As root:   dry.sh TOOL
T="python3 -I $1"; D=/sys/kernel/debug/mt7921_sdr; [ "$(cat /sys/module/mt7921e/parameters/sdr_tx)" = N ] || exit 1; echo Y > $D/tx_dry; F=$(mktemp)
python3 -I -c 'import numpy as np, sys; np.random.default_rng(1).integers(-9000, 9000, 40000000, dtype="<i2").tofile(sys.argv[1])' $F
r() { echo "--- $1"; shift; timeout 40 bash -c "$*" 2>&1 | tail -3; }
r "stdin, 5 MS/s, 3 s" "$T - 5e6 3 < $F"
r "packets: 20 of 10000 samples with pauses of 0.1 s" "for i in \$(seq 20); do head -c 40000 $F; sleep .1; done | $T - 1e6 0 --packets"
r "-20 dB" "$T $F 1e6 3 --db -20"
r "a file without SECONDS: 8 s" "$T $F 1e6"
r "RATE in MHz, unknown option: refused" "$T $F 5.5; $T $F 5e6 --nul 1 | tail -1"
r "+12 dB: refused" "$T $F 1e6 1 --db 12"
r "8 MS/s: refused" "$T $F 8e6 1"
rm -f $F; echo N > $D/tx_dry
