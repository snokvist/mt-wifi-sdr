# Status

_Updated 2026-12-17_

## Works

2.4 GHz (2390-2500 MHz), chain 0, 40 and 80 MS/s continuous, 160 MS/s gapped, live retune, manual gain,
on Ubuntu 7.0.0-48 (FINDINGS "First run").

## Next, in order

1. **5 GHz.** Read the band's A-die state from the vendor firmware on this die: a read-only debugfs hook
   in the stock driver (`mt76_connac_mcu_reg_rr`, `MCU_CE_QUERY(REG_READ)`, addresses `0x99BB0RRR`),
   monitor mode on each channel, both banks `0x000..0xffc` plus TOP. Then the band and per-channel
   tables, the 5 GHz LO bank and VCO band codes, the band bits (`0x160` bit 29, `0x8308_1000` bit 28).
   Re-read 2.4 GHz too, to see how far the author's tables are from ours.
2. **Zero runs.** What blanks the capture at packet onsets, and whether a PHY write turns it off.
3. **Benchmark against the RTL8812BU** (wifi-sdr): same centre, 60 s, floor and sensitivity at matched
   bandwidth, beacon grid. Needs the 8812BUs free (wifi-sdr `coord.sh lock 8812bu`).
4. **Chain 1:** a second ICAP tap, for a two-path comparison with wifi-sdr's A + B.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
