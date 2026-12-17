# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz) and 5 GHz (5150-5850 MHz) on this die's own tables, chain 0 or chain 1 (one at a
time), 40 and 80 MS/s continuous, 160 MS/s gapped, live retune within a band, manual gain, on Ubuntu
7.0.0-48 (FINDINGS "First run", "5 GHz, chain 1, zero runs"). debugfs `mt7921_sdr/phy` and `rf` in SDR
mode for register experiments, every write undone at `sdr-down.sh`.

## Next

1. **Zero runs.** Find the packet-detect / RX-start controls that blank the capture (not the coarse AGC
   force). Candidates: the CCA/packet-detect words in the PHY ranges already dumped (`phy-scan.tar.xz`),
   compared against what changes when the vendor firmware is told to disable CCA, if it can be.
2. **Benchmark against the RTL8812BU** (wifi-sdr): same centre, 60 s, floor and sensitivity at matched
   bandwidth, beacon grid. Needs the 8812BUs free (wifi-sdr `coord.sh lock 8812bu`) and the owner's OK.
3. **2.4 GHz tables A/B:** the author's tables against ours, alternating builds back to back.
4. **Chain selection in the API** (tap 4 / 5), and a look for a two-chain ICAP mode (CR10 packers).
5. **6 GHz:** needs the driver to enable the channels for the readback scan (regulatory / CLC).
6. 60 s runs at 40 and 80 MS/s on both bands.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
