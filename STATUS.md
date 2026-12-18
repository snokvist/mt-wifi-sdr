# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz), 5 GHz (5150-5850 MHz) and 6 GHz (5925-6440 MHz) on this die's own tables; 6 GHz
tunes right (the card's 40 MHz comb lands on n x 40 MHz from every tuning) and streams clean, but no
6 GHz transmitter was in range to receive. **No zero runs** on any tap: bring-up clears chain 0 CSD
`+0x124` [27:24] (FINDINGS "What blanks taps 4/5"). One chain (0 or 1, tap 4/5): 40 and 80 MS/s
continuous, 160 gapped. **Both chains at once** (`MT7921_SDR_CHAIN` 2, Soapy channels [0, 1]): 40 MS/s
each continuous (320 MB/s), 80 each gapped, taken before the digital gain. 60 s runs clean (40 MS/s on
2.4 GHz, 40 and 80 on 5 and 6 GHz). Live retune within a band, manual gain, on Ubuntu 7.0.0-48 (FINDINGS). debugfs
`mt7921_sdr/phy` and `rf` in SDR mode, every write undone at `sdr-down.sh`. Against an RTL8812BU on the
same air: chain 1 is close at 5 GHz (28 against 30.6 dB beacon SNR), chain 0 ahead at 2.4 GHz.

## Next

1. **Receive a real 6 GHz signal** (no 6 GHz AP in range); chain 0's floor falls ~13 dB from 5935 to
   6390 MHz while chain 1's stays: check whether that is gain or noise.
2. **A cabled bench** against the 8812BU, per chain (needs coax and attenuators).
3. 6 GHz above 6440 MHz: NL allows 5945-6425 only, so no vendor state was read there.

Done: 8812BU benchmark, 2.4 GHz tables A/B (ours win), chain selection, 60 s runs, both chains at once,
digital gain and headroom at the dual tap (LNA 3 at 2.4 GHz near strong neighbours, LNA 4 at 5 GHz),
the zero runs (chain 0 CSD `+0x124`), 6 GHz tables.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
