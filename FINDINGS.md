# Findings

Measured on the desk PC's MT7922 (02:00.0, ASIC `79220010`, PCIe 2.0 x1) unless marked otherwise.

## First run, 2026-12-17 (`evidence/2026-12-17-first-run/`)

- **Identity gate:** this die passes (die rev and 40 MHz crystal). Up in under a second; down with all
  501 registers restored; Wi-Fi and Bluetooth back without a reboot.
- **Ubuntu 7.0:** three of six hunks of the 7.2 patch needed rework (`driver/mt76-sdr-ubuntu-7.0.patch`):
  no `regd.o`; 7.0's `skb_linearize` block also frees the skb (hook stays in front); no `layout` struct, so
  `q_rx[MT_RXQ_MCU]` (7.2's `mcu_rxdone_ring_size`, checked against v7.2) is allocated with 512 entries in
  SDR mode. mt7921-common and mt7921e built unpatched from Ubuntu's source have the installed modules'
  srcversion.
- **Rates:** 40 and 80 MS/s continuous, 0 drops and 0 sequence gaps (2 s runs). 160 MS/s: 372 MB/s of
  640, gapped. PCIe 2.0 x1 carries ~373 MB/s; no 8-bit mode, and the 24-bit packer would need 480 MB/s.
- **Retune during a stream:** 4 hops in 2 s, no gap.
- **Reception:** 1 s at 40 MS/s finds 802.11b DSSS on channels 1, 9 and 11. `sdr_check.py`'s 802.11b test
  sees 50 ms, less than one 102.4 ms beacon interval, so "none" on a quiet channel is not a fault.
- **PHY AGC:** at 2412 MHz, 1 802.11b window found on AGC against 1247 with manual gain (LNA 4, LPF 9,
  digital +12). Use manual gain.
- **Zero runs (open):** runs of exact-zero IQ words, almost all 51 long (1.3 us at 40 MS/s), 0.2-0.7 % of
  samples, with manual gain too. 70-99 % are followed by >10 dB of signal, against 4-38 % of random 1 us
  blocks. Inferred: the PHY blanks the capture at packet detect.
