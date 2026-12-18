# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz) and 5 GHz (5150-5850 MHz) on this die's own tables. **Both chains at once**
(`MT7921_SDR_CHAIN` 2, Soapy channels [0, 1]): 40 MS/s each continuous (320 MB/s), 80 each gapped, taken
at another point (before the digital gain) and **without the zero runs**. Or one chain (0 or 1, tap 4/5): 40 and 80 MS/s
continuous, 160 gapped, with the zero runs. Live retune within a band, manual gain, on Ubuntu 7.0.0-48
(FINDINGS). debugfs `mt7921_sdr/phy` and `rf` in SDR mode, every write undone at `sdr-down.sh`. Against an
RTL8812BU on the same air: chain 1 is close at 5 GHz (28 against 30.6 dB beacon SNR), chain 0 ahead at
2.4 GHz.

## Next

1. **Tap 4 without zero runs, in the driver:** chain 0 CSD `+0x124` [27:24] = 0 stops them with no
   spectral cost (FINDINGS "What blanks taps 4/5"). Add it to the SDR set-up, 60 s runs at 40 and
   80 MS/s. Then one chain at 80 MS/s is continuous and clean.
2. **Tap 5's blanking:** only chain 0's `+0x11c` bits stop it, and they stop the DC tracking too. Scan the
   rest of chain 1's CSD, or the band-level AGC words.
3. **6 GHz:** the stock driver enables 5945-6425 MHz once associated (country NL from the AP); the
   readback scan puts the card in monitor mode, where it fell back before. Try with `iw reg set` first.
4. **A cabled bench** against the 8812BU, per chain (needs coax and attenuators).

Done: 8812BU benchmark, 2.4 GHz tables A/B (ours win), chain selection, 60 s runs, both chains at once,
zero runs avoided (chain 2), digital gain and headroom at the dual tap (LNA 3 at 2.4 GHz near strong
neighbours, LNA 4 at 5 GHz), the register that blanks tap 4.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
