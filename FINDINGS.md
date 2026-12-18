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

## 5 GHz, chain 1, zero runs, 2026-12-17/18 (`evidence/2026-12-17-5ghz/`)

- **Reading the vendor state:** `driver/mt76-adie-read.patch` adds debugfs `adie` (both A-die banks
  through the vendor firmware's `REG_READ`, `0x99BB0RRR`) and `mcu_rr` (any MCU-bus range) to the stock
  driver. 2.6 ms per register; a two-bank dump takes 5.3 s with runtime PM and deep sleep off.
  `tools/adie_scan.sh` steps monitor mode through the channels. 6 GHz and 5845+ MHz are disabled in the
  driver here (regulatory), so not read.
- **Our die is not the author's:** at 2437 only 211 of the 459 band-table values match ours. The
  differences sit in port 0 `0x414-0x4d8` and `0x610-0x620`, which look like calibration results.
  `driver/sdr_tables.h` (`tools/gen_tables.py`) now holds this die's state for both bands; the
  author's `sdr_stock_2g.h` is kept but no longer built in.
- **5 GHz synthesizer:** the same one as 2.4 GHz (port 1). Word = f * 2^21 / 100 MHz (VCO at 1.2 f),
  `0xc6c` = 0.6 f / 125 kHz - 2; both match the vendor's readback on every channel.
- **Band state:** 311 A-die registers differ between channels; 2.4 GHz is 281 band + 30 per channel,
  5 GHz 61 band + 250 per channel. Nine PHY fields change with band (results.txt), among them
  `0x83081000` bit 28; chain 1's `0x83091000` bit 28 stays clear in the vendor's state.
- **5 GHz works** (5150-5850 MHz): the home AP's beacons on ch 36 (5180), its 80 MHz channel at 5210
  (80 MS/s, spectra-80msps.png), and another session's camera on ch 140 as a 20 MHz block ~40 dB up.
  A tune across bands stops and restarts the stream (the PHY fields are MCU ops).
- **Chain 1:** ICAP tap `0x830ad448 [11:8]`: bits 1:0 choose the chain, bits 3:2 one of four points in
  the pipeline (tap 8 has ~6x the distinct values). Tap 5 is chain 1: cutting chain 1's digital gain by
  12 dB lowers tap 5's floor by 12.0 dB and leaves tap 4's. No tap carries both chains.
- **Zero runs:** a fixed 1.28 us (40 MS/s) or 1.38 us (80 MS/s) just before a frame's energy rises,
  on every tap point, with manual gain. Inferred: packet detect blanks the capture upstream of the taps.
  Forcing the coarse AGC (`+0xd0`) doubles them. Open.

## Against the RTL8812BU, tables A/B, chain API, 2026-12-18 (`evidence/2026-12-18-bench/`)

- **Same air, side by side** (both at 40 MS/s, simultaneous captures, each with its own antennas: the
  MT7922 with the PC's, the 8812BU with its own). At 5190 MHz the 8812BU had ~12 dB more beacon SNR
  (30.6 against 18.6 dB) and saw 547 frames/s against 388. At 2422 MHz the MT7922 was ahead: beacon SNR
  19.4 against 14.3 dB, 527 frames/s against 459. A gain sweep did not close the 5 GHz gap (best
  21.1 dB at LNA 4, LPF 4, DIG +12). So the gap follows the band, which points at antennas and
  placement more than at either receiver; a cabled bench would separate them (not done).
  **Correction (same day, "Two chains at once"):** this was chain 0. Chain 1 at 5190 MHz has
  27-28 dB beacon SNR and 97-99 % L-STF, close to the 8812BU's 30.6 dB.
- **Preambles:** 99 % (5 GHz) and 91 % (2.4 GHz) of the 8812BU's frames start with a detectable L-STF,
  against 70-74 % on the MT7922: the zero runs blank the start of each frame.
- **Continuity:** 60 s at 40 MS/s on both bands and 60 s at 80 MS/s (5210 MHz) on the MT7922: 0 drops,
  0 seq gaps, 0 device gaps. The 8812BU ran 61 s at 40 MS/s at the same time without a stall.
- **The author's 2.4 GHz tables are worse on this die**, back to back at 2437 MHz, three rounds
  alternating: about 70 L-STF per 3 s against 230-670 with ours, and thousands of ~140 us bursts on a
  1.25 ms grid with a comb of lines about 1 MHz apart (ab-spec.png). Beacon SNR the same. Whether the
  comb is a spur from a mismatched calibration or something real on the air was not checked. This
  may be behind the higher "802.11b window" counts on the first run (not checked).
- **Chain selection:** `MT7921_SDR_CHAIN` (0 or 1, tap 4 or 5; stops and restarts a running stream),
  INFO's spare word reports the chain, and SoapySDR offers two RX channels, one at a time.

## Two chains at once, and no zero runs, 2026-12-18 (`evidence/2026-12-18-dual/`)

The capture mux matches w1700k's MT7996 description (`include/hw/mt7996/dfe.h`, MIT): `+0x440` bit 28
zeroes every sample, `+0x448` [15:12] set gives a constant word, and the tap we used is MT7996's
"domain 1" (SEL1 [15:8], rate [19:18]). Its "domain 0" (mode 0x11, `+0x448` bit 21, SEL0 [7:0], RATE0
[17:16]) also runs here:

- **SEL0 0x0e carries both chains:** even words chain 0, odd words chain 1. Shown by LNA: with chain 0
  at LNA 0 and chain 1 at LNA 4 the even words fall 21.6 dB and the odd words stay (`sel0e_chains.txt`,
  again through the driver in `both_check.txt`). Each half's spectrum has the same band shape as tap 4
  (`dual-spectra.png`); in strong blocks the two halves correlate at a median 0.8 (`domain_corr`).
- **RATE0 sets the word rate:** 3 / 2 / 1 = 40 / 80 / 160 Mwords/s. RATE0 2 with the 40 MS/s filter
  set-up gives both chains at 40 MS/s, 320 MB/s: 60 s with 0 drops, 0 seq gaps, 0 device gaps. 80 MS/s
  each is 640 MB/s, gapped (~373 MB/s). RATE0 3 gives 20 MS/s each but looks decimated without a filter.
- **No zero runs:** 0 runs of >= 8 zero words per second at SEL0 0x0e, against tap 4 at
  40 MS/s (1665 and 2316 per second in two captures). In alternating 3 s captures chain 0 caught 1.7-2x the L-STF of tap 4 at 2437 MHz
  (98/68/94 against 48/37/56) (`dual_vs_tap4.txt`). So the blanking sits after this point.
- **Likely before the digital gain:** floors ~12 dB lower than tap 4 at DIG +12. Not tested directly:
  whether the digital setting acts here (the LNA does).
- Other domain-0 SELs: 0x13 and 0x14 are one chain each (0x14 = chain 1) in the even words with the odd
  words zero; 0x0c is live but barely moves; the rest stall, are zero or are constant (`domain_scan.txt`,
  run stopped after mode 0x11). Not found: a lane mux (`+0x468` has only bits 1-2 and 16-31 writable, no
  effect at 40/160/320), a "PHY1" copy that fills path 1 (`+0x450` [3:0], `+0x454` [23:0], none), and no
  stock PHY word in the dumped ranges (`stock_try.txt`).
- Side find: writing chain 0's CSD `+0xc4` through debugfs does not change its gain (chain 1's does);
  the GAIN ioctl does. Not looked into.

Driver: `MT7921_SDR_CHAIN` 2 = both (written at START by `sdr_rf_rate`: mode, SEL0, RATE0 = divider - 1;
320 refused); the poll guard follows the word rate. SoapySDR: `setupStream(..., [0, 1])` gives two
buffers; `soapy_both.txt` read 40 M samples per channel in 1 s with no gaps.
