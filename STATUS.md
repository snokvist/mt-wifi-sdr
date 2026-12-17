# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz) and 5 GHz (5150-5850 MHz) on this die's own tables, chain 0 or chain 1 (one at a
time, `MT7921_SDR_CHAIN` / Soapy channel 0 or 1), 40 and 80 MS/s continuous (60 s runs clean on both
bands), 160 MS/s gapped, live retune within a band, manual gain, on Ubuntu 7.0.0-48 (FINDINGS). debugfs
`mt7921_sdr/phy` and `rf` in SDR mode for register experiments, every write undone at `sdr-down.sh`.
Against an RTL8812BU on the same air: ahead at 2.4 GHz, behind at 5 GHz (antennas, most likely), and
fewer preambles caught because of the zero runs (FINDINGS 2026-12-18).

## Next

1. **Zero runs.** Find the packet-detect / RX-start controls that blank the capture (not the coarse AGC
   force). Candidates: the CCA/packet-detect words in the PHY ranges already dumped (`phy-scan.tar.xz`).
   A blind bit sweep is long (hours with the host's Wi-Fi down); ask the owner before one.
2. **A cabled bench** (both receivers through the same splitter and attenuators) to compare the
   receivers without the antennas.
3. **Two-chain capture:** look for an ICAP mode that packs both chains (CR10 packers).
4. **6 GHz:** needs the driver to enable the channels for the readback scan (regulatory / CLC).

Done: the 8812BU benchmark, the 2.4 GHz tables A/B (ours win), chain selection, 60 s runs.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
