# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz) and 5 GHz (5150-5850 MHz) on this die's own tables. **Both chains at once**
(`MT7921_SDR_CHAIN` 2, Soapy channels [0, 1]): 40 MS/s each continuous (320 MB/s), 80 each gapped, taken
at another point (likely before the digital gain) and **without the zero runs**. Or one chain (0 or 1, tap 4/5): 40 and 80 MS/s
continuous, 160 gapped, with the zero runs. Live retune within a band, manual gain, on Ubuntu 7.0.0-48
(FINDINGS). debugfs `mt7921_sdr/phy` and `rf` in SDR mode, every write undone at `sdr-down.sh`. Against an
RTL8812BU on the same air: chain 1 is close at 5 GHz (28 against 30.6 dB beacon SNR), chain 0 ahead at
2.4 GHz.

## Next

1. **Single chain without zero runs at 80 MS/s:** chain 2 costs twice the words; a domain-0 SEL with one
   chain and no empty slot was not found (0x13/0x14 leave the odd words zero). Or find what blanks
   tap 4/5 (between SEL0 0x0e and the domain-1 taps).
2. **Digital gain at the dual tap:** check whether it applies; check headroom and clipping on strong signals, scale in
   software.
3. **A cabled bench** against the 8812BU, now per chain.
4. **6 GHz:** needs the driver to enable the channels for the readback scan (regulatory / CLC).

Done: 8812BU benchmark, 2.4 GHz tables A/B (ours win), chain selection, 60 s runs, both chains at once,
zero runs avoided (chain 2).

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
