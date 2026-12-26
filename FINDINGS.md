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
- **Analog filter after a band change (fixed 2026-12-19):** the width is A-die `0x160` [31:30] on both ports, and each band's table resets it to
  20 MHz. START set the rate first and tuned afterwards, so the first stream in another band ran with a 20 MHz filter at every rate, until the next START
  there; a retune within the band kept it. The edges of the span were down by 2-5 dB at 40 MS/s, 4-9 dB at 80 and 7-12 dB at 160 (5 and 6 GHz; more at
  2.4 GHz), which looked like a hump of noise around the centre. Recordings from before the fix can have it. Now START tunes first
  (`evidence/2026-12-19-width/`: 38 of 38 band changes wrong before, 38 of 38 right after, twice).
- **The vendor's 160 MHz digital words keep no write in SDR mode** (`0x83080054`-`5c`, `0x8308102c`, `0x83081040`, `0x830810c0`-`d4`): they read back
  unchanged, and writing them changes the noise floor's shape by no more than about 0.1 dB (chain 0, 160 MS/s, 5250 and 6185 MHz). The driver no longer
  writes them; sessions without any write differ from the others no more than two sessions with the same driver do (up to 2.6 dB, sometimes 0.1).
- **Level between starts:** chain 1 now and then starts 1-2.5 dB higher or lower, the same at all frequencies, with the old order too. Cause not known.
- **One chain 10 or 16 dB too high: a digital gain that wasn't taken over (solved 2026-12-19, `evidence/2026-12-19-gain-latch/`, `-gain-invert/`).** In some SDR
  sessions (13 of 57, then 20 of 86, not all kept as evidence; why only some is unknown) 7 to 30 % of the GAIN calls left the old digital gain in force on a chain, while `+0x108` [29:24] read the
  new one. After loading, and after AGC, the old one is the AGC's: 16 dB on LNA step 4, 10 dB on step 3. The other sessions missed none. Single-tap recordings and levels
  from before the fix can be that much too high; with an older driver, `sdr-down.sh`, `sdr-up.sh` is the cure.
  - **What decides it: which of the six bits change (`rule.txt`, six faulty sessions).** If none of bits 0, 1, 3 changes (chain 0) or none of 2, 4, 5 (chain 1), about a third
    is missed: 244 of 937 and 305 of 807. If one of them does: 14 of 3346 and 6 of 3477; 9 of the 14 with only bits 0 and 5 changing, missed about half the time.
    So the AGC's 16 to 0 is at times missed on chain 0 and its 10 to 0 on chain 1, setting the same gain again doesn't help (`ways.txt`, "twice"), and going by way of 31
    isn't enough: 31 to 27 is at times missed on chain 0 (`fixed-by31.txt`).
  - **Back to AGC had it too, on chain 0:** digital 0 was written while the force was still on, so 0 to 16 came last: missed in about half of the returns, 16 dB too low.
    Releasing the force (`+0xc4`) first cures chain 0 but misses chain 1 at times (22 of 360), so chain 1 keeps it last: 0 of 360 on both (`auto_ways.txt`).
  - **In the driver:** every GAIN first forces a digital gain with other bits: manual the wanted one inverted, auto 0x26. In three faulty sessions (`fixed.txt`; five frequencies,
    digital -26 to 31, half of it after AGC or during a stream), missed on chain 0 / 1: manual 0 / 0 of 2340, the old way 82 / 87 of 540; back to AGC 0 / 0 of 1836, the old way
    222 / 0 of 450. The register alone with other bits first isn't enough (`taps_ways.txt`, "reg 31"). A GAIN takes 2.4 ms, before about 1.2.
  - **No side effects found:** the gain updates stay shut (1 zero run in 78 profiles of 2 s, as rare as before) and the dip is as before. Back on AGC the analog gain returns: the
    dual tap reads within 1.5 dB of its level before the first GAIN in 95 % of the readings (old way 90 %), the rest probably traffic, and never more than 2.1 dB below it.
    Many zero runs where a low digital gain (-5 to -28) met weak noise are probably rounding.
  - **Who saw it:** taps 4 and 5; the dual tap comes before the digital gain. Taps 0, 8 and 12 of chain 0 are after it too (`taps_ways.txt`). In wifi-sdr: 80 and 160 MS/s.
  - **Check:** at digital 0, on 5 or 6 GHz, the noise on the single tap and on the dual tap agree within 0.5 dB (`latch.py`; 2.4 GHz traffic blurs it).
  - **Tried first, left out:** opening the gain updates (chain 0 CSD `+0x124` [27:24] = 0xf). Alone, for 20 ms, it missed 158 of 1080 on quiet frequencies (chain 0); with steps of the
    analog gain none of 959, but closing them takes effect late, sometimes not within 5 s, with zero runs until then (`tried-not-merged.patch`).
- **The dip at the centre follows the AGC state the gain updates were shut in (2026-12-19, `evidence/2026-12-19-dip/`).** It is in the samples. At 160 MS/s, LNA 4,
  LPF 7, 6130 MHz, 0.2 / 0.5 / 1 / 2 MHz off centre: about -7 / -2 / -0.7 / -0.2 dB (narrow) or -17 / -10 / -5 / -1.5 dB (wide). Less gain makes both shallower
  (`notch2.txt`). Shut while on 160 MS/s: about -3 / -0.5 dB (step 4) and -12 / -5.5 dB (step 3) at 0.2 / 0.5 MHz; probably the rate, not tested (`dcstate.txt`).
  - **What sets it:** the AGC's LNA step at the last gain update before they are shut, CSD `+0x3ec` [30:28] of the chain (read only, our reading of it): 4 narrow, 2 and 3
    wide, without exception with the AGC in charge (`dcreg.txt`, `dcstate.txt`, `dipfix*.txt`). It then stays, through START, TUNE, sweeps, band and gain changes.
    Shut under a forced gain, step 4 doesn't mean narrow (18 of 123); step 3 was never narrow (0 of 45, `dcstate.txt`).
  - **In the driver (`sdr_dip_narrow`):** reopens and shuts the updates at 6130 MHz, then tunes back to 2437 MHz, until chain 0 reads 4 (10 retries at most). At 6130 and 6340 MHz all 400 tries ended on 4, at 2437 MHz 31 of 200 (`dcway.txt`); after the tune back 33 of
    60 were still on 4 (`dcmove.txt`). Narrow on chain 0 in 28 of 28 starts, 17 of 44 with the driver before (four series;
    6 of 10 side by side, `dipfix.txt`). Without the 100 ms before the first
    look 4 of 20 starts went wide afterwards (`dipfix-nowait.txt`).
  - **What it costs:** chain 1 ended on 4 in none of these 28 starts, so it is wide now; before, in some starts, narrow. A program that stays on AGC (the default of the SoapySDR module removed on 2026-12-20) gets chain 0 at LNA step 4, so a strong signal may clip sooner (not measured). Zero runs: 4 of 28 starts had one in 7 s, before 2 of 10; but one
    start of the version before the wait had 26. Only at this desk, with Wi-Fi traffic at 2437 MHz.
  - **Not certain:** in 1 of 73 later starts chain 0 was still on step 3 after the 10 retries (`evidence/2026-12-19-gain-invert/dip-steps.txt`), and the dip was wide
    (-17.3 / -10.1 dB at 0.2 / 0.5 MHz; `ways.txt`, start 2). The kernel log says so: "LNA step 3 kept after 10 retries".
  - Forcing LNA 0, LPF 0, digital 0 before shutting brought zero runs in 33 of 40 tries and mostly a wide dip (`dclast.txt`).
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
- **5 GHz works** (5150-5850 MHz, but see "The top of 5 GHz" for 5805-5850): the home AP's beacons on ch 36 (5180), its 80 MHz channel at 5210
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
- **Before the digital gain:** floors ~12 dB lower than tap 4 at DIG +12; the digital setting has no
  effect here (next section).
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

## Gain at the dual tap, 2026-12-18 (`evidence/2026-12-18-gain/`)

- **The digital gain does not act at SEL0 0x0e:** at LNA 4 / LPF 4 the floors stay at 42.1-42.3 dB
  (chain 0) and 40.1-40.5 dB (chain 1) from digital -12 to +24; tap 4 moves 12 dB per 12 dB step
  (29.9 / 42.0 / 54.0 / 66.0). The dual tap equals tap 4 at digital 0 (`gain_2437.txt`).
- **Headroom:** 14-bit, full scale +-8191. At 2437 MHz with LNA 4 / LPF 4, 0.0001-0.014 % of samples reach
  |I| or |Q| >= 8000 (strong frames, ~36 dB over the floor); tap 4 at the usual digital +12 clips 0.29 %
  of samples (2 % at +24). The LNA steps ~6 dB per index, LPF is not monotonic here (floors 34.3 / 42.1 /
  32.2 dB at LPF 0 / 4 / 9).
- **A lower LNA costs little at 2.4 GHz, more at 5 GHz** (`lna_snr.txt`, 3 alternating rounds of 3 s):

  | | LNA 4 | LNA 3 | LNA 2 |
  |:--|:--|:--|:--|
  | 2437 beacon SNR, chain 0 / 1 | 13.5 / 19.2 dB | 13.4 / 19.1 | 13.0 / 18.7 |
  | 2437 samples at full scale, chain 0 | 0.008-0.014 % | 0.0001-0.0003 % | 0 |
  | 5190 beacon SNR, chain 0 / 1 | 21.5-22.8 / 22.2-23.8 dB | 20.6-21.9 / 21.1-23.0 | 17.9-19.8 / 18.7-20.4 |
  | 5190 samples at full scale | 0 | 0 | 0 |

  So: LNA 4 at 5 GHz, LNA 3 at 2.4 GHz where strong neighbours clip; scale in software (digital gain is
  only for taps 4/5).

## What blanks taps 4/5, 2026-12-18 (`evidence/2026-12-18-gain/`)

Bit by bit through chain 0's CSD (`0x83000000..+0x3dc` without the gain forces and `+0xdc`), tap 4 at
2437 MHz / 40 MS/s, zero runs per 0.3 s capture (`blank_scan.py`, `blank_scan_csd0.txt`; baseline
~1400-1800/s, every bit put back):

- **Thresholds:** clearing `+0x120` bits 18-21, `+0x13c` bits 12-13, `+0x0f8` bits 26-30 or `+0x0fc` bits
  3-5 / 13-14 raises the runs to 5000-18000/s. Chain 1's `+0x120` and `+0x13c` do the same on tap 5
  (`blank_scan_csd1_100.txt`). These look like packet-detect thresholds: the blanking follows detection.
- **Chain 0 CSD `+0x124` [27:24] = 0 (stock 0xf) stops tap 4's blanking with nothing else changed:**
  0 runs/s at 2437 / 40 MS/s and 5210 / 80 MS/s, DC notch and band edges within 0.5 dB of stock
  (`r124.txt`). It takes effect from the second capture after the write (the first at 80 MS/s still had
  1589/s). Any value other than 0xf stops the runs; 1, 6 and 11 also raise the busy share (28-78 %),
  so 0. In alternating 3 s captures tap 4's L-STF rose from 23 % / 64 % to 87 % at 2437 with the same
  beacon SNR (`unblank_2437_40_ch0.txt`).
- **Tap 5 too, when written at bring-up:** written by debugfs mid-session, neither chain's `+0x124`
  changed tap 5's runs at 5190 (`r124.txt`); written in the driver's bring-up (below), tap 5 has none.
  Not understood why.
- **Chain 0 CSD `+0x11c` bit 4, 19 or 24 set stops both taps' blanking** (tap 5 too,
  `unblank_5190_40_ch1_csd0.txt`), **but costs the DC tracking:** DC goes from a -2..-3 dB notch to
  +3..+7 dB over the band, and at 5190 the noise beyond 5 MHz drops ~3 dB relative to the inner band,
  also on the dual tap (`psd_shape.txt`); floors +0.7-1.2 dB. Chain 1's `+0x11c` does nothing. So the
  blanking looks like the DC loop re-settling at packet detect (1.3 us).
- Nothing in chain 1's CSD `+0x100..+0x13c` stops tap 5's runs.

**In the driver** (`sdr_capture_ops`, undone at `sdr-down.sh`): from the first capture, 0 zero runs in
60 s at 2437 / 40 MS/s and 5210 / 80 MS/s on tap 4, 60 s at 5190 on tap 5, 10 s at 2437 on tap 5, all
with 0 drops and gaps (`unblank_60s.txt`). Control: `+0x124` back to 0xf by debugfs brings the runs back
on both taps (1340-1390/s on tap 4, 730-880/s on tap 5), 0 takes them away again from the second
capture (not always, see "One chain 10 or 16 dB too high"). With it, L-STF 95-100 % at 5190 and 79-93 % at 2437 on taps 4, 5 and the dual tap, same
beacon SNR as before (`unblank_report.txt`). The first capture at 2437 after a 5 GHz band switch once
showed a 3.5 dB lower floor and thousands of short bursts; the next was normal. Not followed up.

**The field gates gain updates; chain 1 needs its own clamp** (`evidence/2026-12-18-6ghz/r124_mask_2437.txt`,
`chain1_gain_2437.txt`): with `+0x124` [27:24] at any value but 0xf, chain 1's gain stays where it was when
the field changed (floor 45.8 at LNA 4 and LNA 0; after a pass at 0xf with LNA 0, 19.6 at both), while
chain 0 still follows because the GAIN ioctl also clamps it in the A-die (port 1 `0x768`). So the blanking
is the PHY applying a gain update at each packet detect, and the earlier "chain 0's CSD `+0xc4` does not
change its gain" fits: the A-die clamp is what moves it. Port 0 `0x768` clamps chain 1 the same way
(40.4 / 19.6 dB at LNA 4 / 0 with the field at 0); the GAIN ioctl now writes both ports. Opening the field
around a GAIN call also works (not always, see "One chain 10 or 16 dB too high") but lets runs through for a while (140-320/s). With both clamps, LNA 4 -> 0
moves both chains on all bands (2437: 42.4 / 41.2 -> 21.0 / 20.5 dB; 5800 and 6140 likewise,
`lna_floors_fixed.txt`). So from the `+0x124` change (9008a0a) to this fix, chain 1 ignored the GAIN ioctl.

## 6 GHz, 2026-12-18 (`evidence/2026-12-18-6ghz/`)

- **Readback:** monitor mode drops the association, and with it the AP's country: the domain falls to
  world (00) and 6 GHz is disabled. `iw reg set NL` (the AP's country) first; then `adie_scan.sh` reads
  5955-6415 MHz (24 channels, `captures/adie6-2026-12-18`) and PHY state at 5955 / 6175 / 6415
  (`captures/phy6-2026-12-18`). 5845 / 5865 stay disabled in the driver.
- **Synthesizer:** the 5 GHz law holds (word = f * 2^21 / 100 MHz, `0xc6c` = 0.6 f / 125 kHz - 2, both
  match the readback at 5955, 6175, 6415). The VCO band code (port 1 `0xc04`/`0xc08` [31:21]) falls
  with frequency (0x696 at 5955 to 0x591 at 6415); 6 GHz has its own channel table: 171 band and 167 per-channel registers (`tools/gen_tables.py`, band `6g`, on
  `adie-all-2026-12-18` = `evidence/2026-12-17-5ghz/adie-scan.tar.xz` plus `adie6-scan.tar.xz`).
- **Tables:** the 2.4 and 5 GHz tables stay as they were (only registers that differ between their own
  channels); the 6 GHz table also holds 27 registers only 6 GHz changes (mostly port 0 `0x56c-0x588`,
  `0xfcc`, `0xfd4`). Leaving 6 GHz, the driver first puts back every A-die register the 6 GHz tables
  wrote (undo log), then writes the new band. (9008a0a briefly wrote those 27 on 2.4 / 5 GHz too, and
  chain 1 read ~5.5 dB higher; that was chain 1's gain frozen by `+0x124`, above, not the 27 registers.)
- **PHY:** the band fields already in the driver take their 5 GHz values. The vendor also changes
  `0x83081034`, `0x83081160`, `0x83081164` and twelve `0x830a00xx` words for 6 GHz, but in SDR mode those
  read 0 or a live value (different at each bring-up) and keep no write; only `0x830a0080` [7:4] does
  (`phy6rows_at_bringup.txt`, `roundtrip.txt`). It is written on entering 6 GHz and put back from the
  undo log on leaving.
- **Reception, radiated CW** (`rx_tone*.py`/`.txt`): the RTL8812BU on bus 8 port 1 (wifi-sdr
  `wsdr_txprobe cw`, path A, RF gain 0 and TX power 0, the lowest, 6 s bursts, owner OK; the radiated
  guard takes channels 199 / 229 on wifi-sdr branch `tx-6ghz-test`) at 5805, 5995 and 6145 MHz. Both
  chains see it 28-32 kHz below nominal (the two crystals) and lose it when TX stops:

  | MT7922 LNA 2 / LPF 4 | 5805 | 5995 | 6145 MHz |
  |:--|:--|:--|:--|
  | chain 0 tone | -10.9 dBFS | -9.6 | -17.5 |
  | chain 1 tone | -18.0 dBFS | -19.0 | -30.7 |
  | over the median 610 Hz bin, chain 0 / 1 | 88.7 / 83.5 dB | 89.1 / 79.7 | 85.5 / 69.6 |

  The table is `rx_tone_final.txt`; `rx_tone.txt`, `rx_tone_lna0.txt` and `rx_tone_fixed_lna0.txt` predate
  the chain 1 clamp (chain 1 at a frozen high gain there). At LNA 4 the tone clips (37-50 % of samples at
  5805 / 5995). The chain 0 - chain 1 gap (7, 9-11, 13 dB)
  and the drop at 6145 mix antennas, geometry and the 8822B's own TX response; not a sensitivity figure.
- **No 6 GHz access point in range** (a stock scan found none). Tuning also checks out without a signal: the
  card's own 40 MHz comb (likely its 40 MHz crystal) lands on exactly 6080.000, 6240.000 and 6400.000
  MHz from tunings 10 MHz apart, +11 to +23 dB (`sixg_check.txt`). The pixel-clock lines used as a check
  on 5 GHz were absent (also at 5197.75), so not used.
- **Streams clean:** 60 s at 6175 MHz both chains 40 MS/s each and chain 0 at 80 MS/s, 0 drops, 0 gaps,
  0 zero runs. A round trip 2437 -> 6175 -> 2437 / 5190 leaves 2.4 and 5 GHz as before (`roundtrip.txt`;
  that build still wrote the 6 GHz PHY words that keep no write, the final one only `0x830a0080`;
  `sixg_check.txt` and `fresh_5190.txt` are from the final build).
- The floors in `sixg_check.txt` (chain 1 ~10 dB over chain 0 toward 6.4 GHz) were taken with chain 1's
  gain frozen (above); with both clamps the chains sit within ~4 dB at 6140 (`lna_floors_fixed.txt`).

## Gain calibration and a side-by-side, 2026-12-18 (`evidence/2026-12-18-gaincal/`)

A radiated CW from the RTL8812BU on bus 8 port 1 (lowest TX power, 9 s bursts, owner OK) as a fixed level,
at 5805 and 6145 MHz; each burst starts and ends on LNA 0 / LPF 0, and the level held within 0.5-0.8 dB
(`gaincal.py`, `gaincal.txt`). Gain over LNA 0 / LPF 0, dual tap:

| | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|
| LNA (mean of 2 chains x 2 freqs; spread) | 0 | 7.6 (0.6) | 13.4 (1.0) | 20.2 (2.7) | 26.1 (2.5) | | | | | |
| LPF (spread <= 0.2 dB) | 0.1 | 2.0 | 3.8 | 5.7 | 7.7 | 9.5 | 11.4 | 13.4 | 15.2 | **-2.5** |

- LPF 9 is below LPF 0: not the top step. The ioctl still takes it; wifi-sdr's Receiver uses 0..8.
- Digital (taps 4 and 5): exactly 1.0 dB a step, -24..+24, both chains; tap 4 at digital 0 is the dual tap's
  level (within 0.4 dB).
- C/N0 (tone over noise density): at LPF 0 it rises with the LNA and levels off at LNA 3-4 (chain 0 at
  5805: 107.0, 113.4, 117.2, 118.8, 119.3 dB-Hz): LNA 4 is where the card's own noise stops mattering.
  LPF steps at LNA 0 add ~7 dB of C/N0 over 0..8, so later stages limit there.
- **The first side-by-side failed:** the second RTL8812BU (bus 1 port 1, 20 MS/s gapped through wsdr::Receiver)
  saw the tone at -4.6 to -7.6 dBFS for every gain from 0 to 45 dB (`gaincal_812lowgain.txt`): saturated ahead
  of its ADC, its twin a few cm away. Its C/N0 numbers are not a comparison. A real one needs the two dongles
  apart (a USB extension) or the TX antenna off.

## Side-by-side with a weak carrier, 2026-12-18 (`evidence/2026-12-18-gaincal/sidebyside.*`)

The CW above saturates the second 8812BU because its LO injection (RF 0x58 bit 1) is on. With it off and the
LO-leak IDAC gated to RF 0x58 (0xDF[4]; wifi-sdr `wsdr_txprobe lok`, path A, gain 0, TX power 0, channel 161,
owner OK), the carrier is the residual leak: ~60 dB below the CW at the calibrated null, and every +6 IDAC
codes in I adds ~6.7 dB, a ladder with no attenuator. (An 8812BU only receiving leaks nothing visible.)

| IDAC dI | 0 | +6 | +12 | +24 |
|:--|:--|:--|:--|:--|
| MT7922 chain 0 / 1, C/N0 dB-Hz (LNA 4, LPF 0) | 59.7 / 55.6 | 66.6 / 62.4 | 73.2 / 68.9 | 79.9 / 75.7 |
| 8812BU path A / B, C/N0 (30 dB) | 66.1 / 69.1 | 73.0 / 75.8 | 79.3 / 81.5 | 84.5 / 86.2 |
| step, MT7922 ch0 / 8812BU A (dB) | | +6.7 / +7.0 | +6.6 / +6.7 | +6.7 / +6.6 |

- Both receivers are linear over these 24 codes (the steps agree within 0.3 dB; at 45 dB the 8812BU
  compresses at the top step, -7 dBFS).
- Both are limited by their own front-end noise: more gain (MT7922 LPF 8, 8812BU 45 dB) changes C/N0 by
  <= 0.6 dB.
- The 8812BU gets 6.5 dB more C/N0 than chain 0 and 10-13 dB more than chain 1, at every level. The source
  sits a few cm from that 8812BU, so this mixes path, antennas and noise figure; it cannot rank the
  receivers. The far-field comparison is the beacon one ("Against the RTL8812BU" above: chain 1 within ~3 dB
  of the 8812BU at 5190 MHz).
- To split noise figure from geometry: the same burst with the two receivers' antennas at the same distance
  from the source (a USB extension), or with them swapped.


## Sample gaps on a busy PC, 2026-12-18 (`evidence/2026-12-18-gaps/`)
- The host's receive threads came late at normal priority, the card's program stood still for up to 2.6 ms and samples were lost. With
  8 compilers running 12 of 12 ten-second streams had such a pause, with the threads at real-time priority (set at setup) 0 of 11. Not
  from retuning or the card's interrupts. Earlier "0 gaps" runs were on a quiet PC.

## TX: the tone generator, 2026-12-18 (`evidence/2026-12-18-tx/`, `results.txt`)

Owner OK: radiated, 5805 MHz only, chain 0, tone power 0, bursts of at most 8 s; two RTL8812BUs receive at
5800 MHz (`tx_watch.py`). The PHY writes are the vendor firmware's TxTone sequence as github.com/n0p/mt7921-re
decompiled it for the MT7921 (unlicensed, AI-assisted, unverified there). No IQ playback path is known on this
family (mt7921-re; MtkWifiRev's nullcon 2026 talk lists "TX of raw I/Q" as future work).

- **It transmits from SDR mode.** `mt_tone.py` replays the sequence through our MCU program (`0x83x0c000`,
  `0x830ad4d0/d8`, `0x83x0c508`, `0x8308fc00/08/0c`, `0x83x0d008` low half, `0x8308/9000 4/8`, `0x8308/9fc20`, load
  pulse, GO): a carrier at 5805 MHz, -4 dBFS on an 8812BU at gain 0 a few cm away. Stock values on this die match
  mt7921-re's (`0xc0c80806`, `0x01010101`, `0x1c10`; our `d008` also has bit 16, kept).
- **Stopping needs a PHY reset.** Writing the 17 registers back (all read back right) leaves the TX path on: a
  carrier 40-55 dB under the tone stays until `sdr-down` (`tx-persist.json`). Writing back every other register that
  changed (A-die both ports, 20 PHY pages, 74 registers; `leak-bisect-*.json`) doesn't end it: most of them are live
  TX status and change back at once (`0x83x80c60` -> `0x06000000`, `0x8300d0f0`, `0x830ad9a4..b0`, A-die `0x5f0`-`0x620`,
  gain block). The vendor's stop values and toggling the tone block don't either. **`RST_CTRL` `0x83080014` =
  `0x38048`, then 0** (mt7921-re's ContiTx stop) does (`leak_actions.json`: -63 -> -79 dBFS = before the tone;
  `0x83090014` after it changes nothing more). `mt_tone.py` now pulses it; after every burst since, 5805 is back
  to the floor at once (11 bursts), and RX still works afterwards (`rx_sanity.py`: 0% zero words).
- **No drift once stopped properly.** Six 2-6 s bursts from a clean bring-up, three of 6 s back to back: the
  carrier stays within 5 kHz (-39..-44 kHz on one 8812BU, +24..+20 on the other: the crystals) and within 0.6 dB.
  The 1.4-1.75 MHz runaway seen first happened only with the TX path left on for minutes and re-triggered by each
  burst; it isn't the synthesizer's normal behaviour. No "collapse" either.
- **The DC word is a working I/Q DAC, with an offset.** At DC 0..64 (I=Q) the level doesn't move, because the
  carrier is dominated by a fixed term; rotating a 256 word through 0/90/180/270 deg inside one burst moves the level
  in step (-4.7 / -6.6 / -9.1 / -7.0 dBFS, `s3-dac1.json`), which fits a term of about (+1024, +68) in DC-word
  units. **DC (-1024, 0) cancels it by ~47 dB** (-6 -> -53 dBFS; neighbours (-1024,-68) -23 dB, (+-64 on I) -21 dB;
  `s3-null1.json`). So the usable DAC is about +-1023 on I and +-2047 on Q around (-1024, 0). The vendor's default
  word `0x0c000c00` (-1024, -1024) cancels the same I term, so its tone is the Q part.
- **The vendor firmware's own single tone** (stock mode, `driver/mt76-test-ctrl.patch`: TEST_CTRL through debugfs
  `test_ctrl`, allowlisted; MediaTek `rftest.h`: `RF_AT_FUNCID_COMMAND` 1 with `SINGLE_TONE` 15 = mt7921-re's
  dispatcher id and `STOPTEST` 0, `POWER` 2, `ANTENNA` 5, `CHNL_FREQ` 18, `SET_TX_PATH` 113; `vendor_tone.py`,
  monitor mode at 5805): it sets the same PHY state as our replay (`fc00` `0xc0830000`, `fc08` `0x0c000c00`, `c000`
  `0x00274027`, `c508` `0x80008000`, `d008` `0x1dd0`, `0x8308000[48]` `0xffffff`, `d4d0` `0x131f1f01`) but radiates
  nothing until the test-mode channel is set: power 0, 4, 8, 0x10 and TX path 1 / 3 without it stay at the floor.
  With `CHNL_FREQ` = 5805000 (kHz; it reads back 0) the tone comes up ~0.5 s later at the same frequency as ours
  (same crystal offsets) and about the same level at power 0, stable within 4 kHz and 0.6 dB over 6 s; STOPTEST
  ends it cleanly. Test-mode queries: temperature sensor `0x003a0048`-`0x003c0049`. No firmware log with fw_debug 1.
- Side notes: a fresh SDR bring-up tuned to 5805 radiates nothing visible there; the line first taken for "the RX
  LO leak" was the leftover TX. An 8812BU at gain 0 a few cm away sees the tone at -4 dBFS (close to clipping).
  `mcu_rr` reads in stock mode take ~5.6 ms each; SDR-mode debugfs reads ~85 us.
- **On-chip DAC (program command 3, debugfs `dac`).** The program writes null + amp * exp(j phase) into the DC word
  from a 256-entry Q15 table (data loads from ILM work), paced by the 1 MHz timer in 1/256 us steps or free-running,
  until a sample count, the host's stop word or a deadline it caps at 8 s itself; then it turns TX off on its own
  (null word, tone and tone path off, RST_CTRL pulse). `mt_tone.py --dac`; amp 512 around (-1024, 0), 5805 MHz:
  - 250 kS/s paced, +100 kHz: exactly 750016 samples in 3.000 s; the line at +100 kHz (-14 dBFS), image -33 dB,
    carrier -33..-44 dB; zero-order-hold copies at f -/+ 250 kHz nearly as strong (no reconstruction filter).
  - 1 MS/s paced, +250 kHz: 4000064 samples in 4.000 s; image -31 dB, carrier -34..-43 dB, copies at -750 / +1250 kHz
    -9 / -14 dB (sinc: -9.5 / -14), spurs from the every-64-samples check at +-15.6 kHz -41 dB.
  - Free-running: 2.91 MS/s (mt7921-re: 1.45 through a debug call), with +-45.5 kHz (rate / 64) spurs ~21 dB down
    from the uneven check. Paced tops out at 1.61 MS/s: the timer read per sample (~280 ns) is the cost.
  - `sdr_check.py` passes on the new program; 5805 quiet after every run.
- **Host-fed samples (program command 4 PLAY, debugfs `play`).** Where a ring can live: of the 64 KiB SYSRAM window
  (`0x00400000`, BAR0 `0x80000`) only the lower 32 KiB is RAM (`0x408000`+ reads 0 and ignores writes). Its first
  2 KiB has structure; `0x400800`-`0x407bff` is high-entropy leftover (no strings or zeros) that nothing touched in
  SDR mode. A pattern in `0x403c00`-`0x407bff` survived 20 ops, a capture, `sdr_check.py` and 30 s idle, and the MCU
  reads what the host wrote (`sysram_fill.py`), so the ring is there: 4096 ready DC words. The driver primes it,
  starts the command and refills it with `__iowrite32_copy` as the program publishes its position (every 64
  samples); fewer than 64 ready ends it as an underrun, and the program turns TX off itself as for `dac`.
  - 1 MS/s: 3 / 7 s of samples played exactly (3000000 in 3.000000 s, 7000000 in 7.000000 s), no underrun;
    1.5 MS/s (period 171/256 us): 4.5 M samples in 3.006 s, no underrun (6 MB/s of MMIO).
  - **Arbitrary modulation works:** FM at +200 kHz, 20 kHz tone, 48.1 kHz deviation (index 2.405, the J0 null):
    carrier 35-36 dB under J1, J1-J2 1.2 / 2.3 dB (theory 1.6), J1-J3 7.9 / 9.0 dB (theory 8.3), sidebands
    symmetric within 0.5 dB (`s5-play-p2.json`).
  - **I/Q pre-correction** (host side, Q' = (1+alpha) Q + beta I) in one burst of 0.3 s segments (`iq_sweep.py`):
    alpha -0.04, beta +0.01 takes the image from -33 to -53..-56 dBc; the null at (-1024, -2) takes the carrier to
    -47..-49 dBc on bus 8 (one DC count is ~-54 dBc at amp 512).
  - **No playback spur; the ±rate/64 "spurs" were the analysis** (session 6, `fine_psd.py`: contiguous banks stitched
    into 65536-point Blackman-Harris FFTs, 305 Hz bins, aligned on the line per FFT). The old reading took the max of
    ±3 Hann bins around an assumed crystal offset that had drifted ~2 kHz, so it read the line's own skirt (bus 8
    "-29 dBc" was the line at +9.8 kHz). Aligned, bus 8 shows the same skirt on a plain carrier (no DAC), the on-chip
    NCO and host-fed play within ~1 dB: -34 dBc at ±2 kHz, -50 at ±10, humps ~-49 at ±16, -53 at ±28, -55 at ±39 kHz,
    and discrete lines at ±1.83 kHz -34 dBc. Bus 1 (single-bank FFTs) has no humps (-55..-60 dBc at 15-50 kHz): the
    humps are bus 8's receiver. Tones at +50/+100/+200/+400 kHz in one burst: ±15.625 kHz stays -49/-49/-49/-47 dBc
    (a timing glitch would rise 18 dB) and only 2-6 dB over controls at ±12/±19 kHz. Any real playback spur is under
    that skirt. The ±1.83 kHz lines are bus 8's own: bus 1 streaming gap-free at 2.5 MS/s (38 Hz bins) sees a
    smooth skirt there (-43 dBc at 1 kHz, -49 at 2) while bus 8 shows them at -34.8 dBc at the same time.
  - **The carrier is a real leak with two components, not a bus-1 artefact.** Its absolute level doesn't change as
    the tone steps 512/256/128 (bus 8 -60.8/-60.2/-60.3, bus 1 -46.3/-46.1/-46.0 dBFS) while the tone falls 6 dB a
    step, so no receiver product. A null grid (DC ±16/±32 on I and Q, 0.5 s each) puts the I null at -1024 for both
    receivers but the Q null at ~-2 for bus 8 and ~-10 for bus 1 (equal readings at -2/-18 and +14/-34): one source
    nulls at the same word everywhere, so two paths mix differently at the two positions; the best null depends on
    where the receiver is. Leaving every chain-1 write out (`mt_tone.py --chain0-only`) changes nothing (all points
    within 0.5 dB): chain 1 isn't the second source, and the chain-1 side of the sequence doesn't radiate measurably.
- **The core has a cycle counter: pacing on it is clean to 2 MS/s.** PROBE (command 5) reads `$CPU_VER`
  `0x1a400017`, `$PSW` `0x9` (superuser, interrupts enabled) and `$MSC_CFG` `0x59294465` (bit 2: performance
  monitor), then counts `$PFMC0` with `$PFM_CTL` = 1: 12,800,006 cycles per 100 ms, a 128 MHz clock locked to
  the 1 MHz TIMER within ~1 ppm. PLAY with header `PLYC` (`mt_tone.py --play-clock cycles`) paces on it: one
  instruction per poll instead of a 280 ns TIMER read, any rate (period in 1/256 cycle), and its housekeeping
  spread over four samples (one SYSRAM access each), because doing it in one sample released the next up to
  0.7 us late, 1 sample in 64. With the tone off, samples released 16+ cycles late: 2 in 7 M at 1 MS/s (both at
  the start, so no interrupts get in), 5 in 3 M at 1.5 MS/s, 11 in 4 M at 2 MS/s; 2.5 MS/s keeps the count
  exact but a quarter of the samples are late; ~2.6 MS/s is the loop's ceiling. On air (bus 8): at 1.5 MS/s the
  TIMER clock's uneven steps put lines at the wanted ±500 kHz (-28 dBc) and ±5.8 kHz (-29 dBc); the cycle clock
  leaves nothing above the receiver's skirt, ±rate/64 at -61 dBc. 2 MS/s is as clean, image -57 dBc, carrier
  -54 dBc, zero-order-hold copies at ±rate where sinc puts them (-26 dBc at 2 MS/s).
- **Toward 5-10 MS/s: what the bus allows** (BENCH, command 6 at `faf3024`, 128 MHz cycles). A store to the DC word takes
  21.6 cycles (168 ns) whatever the PHY was last set to; data RAM loads and ALU work run alongside it, but a SYSRAM
  load (15 cycles) or any second store waits for it. So the DC word takes at most ~5.9 MS/s (8.4 with the bus overclocked: "Past 6 MS/s"), 10 MS/s is out of
  reach for any MCU loop, and samples fed through SYSRAM cost a load each (arbitrary 12-bit I/Q ~3.2-3.5 MS/s).
  Linear interpolation on the MCU ('PLI', N <= 8) runs the DAC at 4.5 MS/s exactly (tone off; 4.63 ceiling)
  but the signal bandwidth stays the ring-word rate. No public source or vendor firmware shows a TX playback
  engine (two Opus research passes; the MT7922 firmware is encrypted, the MT7961 one shows only capture).
- **Arbitrary 12-bit I/Q at 5 MS/s on air** (DPLAY, command 8), streamed from the PC: QPSK at 2.5 Msym/s, 0-1 of
  ~204000 symbols wrong per burst (four streamed bursts, 2 and 7 s; two of them on both receivers), EVM with the level tracked
  5.0-6.0 %, 3.2-4.4 % for one 96 KB waveform repeated. With the TX path re-armed every 13 ms (below): 31-43 wrong. **B/W NTSC video as FM** streamed the same
  way locks and shows a moving picture (`vid.py`; `s12/video-5805.png`). The download agent (PDA) writes the
  samples into data RAM: set address/length (`0x54000800`/`804`) and send `FW_SCATTER`, as for the program image
  (122-157 MB/s); the loop reads its 96 KB ring there for free.
  - Message size decides the quality: a transfer slows DC stores from 21.6 to ~34 cycles and they queue on the bus, so
    the output runs late without the program noticing. 256-byte messages: 37.5 % EVM; 64 and 128: 8.3-9.5 %;
    32: 6.3-6.7 %. Messages this small need the driver's own descriptors (one register write each).
  - Wrong symbols at each 4096-sample block start came from the block's one SYSRAM load, which waits behind the DC stores. The host
    now tags each word with its lap's parity and the program reads only data RAM: gone at 4-5.3 MS/s, ~20 of 237000 left at 5.8.
  - The large EVM swings (3.5-18 %) are not the transmitter: broadband noise locked to the 50 Hz mains, there with the MT7922 in
    Wi-Fi mode and from 5200 to 5800 MHz, switches the 8812BUs' gain by 7-16 % every cycle. Use `evm.py`, which tracks the level.
  - **The PHY now and then switches the tone's TX path off by itself**, within 0.4 ms, most often soon after the start but also in mid
    burst, in clusters; 3 of the first 49 bursts were silent or cut short. Not the beacons, not the mains noise, not the vendor's `d4d0`
    values. **Trigger: the card's own MAC receiver**, left on by the bring-up. The RST_CTRL pulse after every burst wakes it for
    ~0.1 s (40 of 40), and a burst started then is switched off again and again: 10 bad starts in 20, with the receiver off 0 in 20.
    `MT7921_SDR_TX` now sets ARB_SCR `0x820e3000` bit 9 (RX off) for the burst: 40 provoked 1 s bursts, no dropout (results.txt
    101-105). `mt_tone.py` doesn't. The A-die's `0x1a4` (port 1) tells (`1f4` on, `1d4` off, 66 of 66); `0x8308102c` and A-die `0x160` don't.
    Writing `0x830ad4d0/d8` back and on again brought it back 22 of 25 times; repeating the start or RST_CTRL alone doesn't. DPLAY
    did it every 1/8 s as a safety net until 2026-12-19 (now only with debugfs `dplay_rearm`; "Transmit stream"): an 18-22 us dip,
    and at every 16 blocks it damaged 5 % of the frames (results.txt 106). **Receiving is disturbed for up to 0.24 s after a
    burst** (wrong level, 1.3 us zero runs; the pulse wakes the receiver), so START waits until 0.3 s after one. The receiver can't stay
    off instead: the samples then freeze or stop (112, 113).
  - **Power:** field `0x83x0c508` [23:16], 0.12 dB per step, even from 0 to 80 (+9.5 dB) with samples at 1/4 of full
    scale; 5 MS/s data stays as clean as at 0 (117). Full-scale samples above 0 are not tested. `MT7921_SDR_TX_GAIN`
    sets it, 0 to 80 and 0 again at every open (114, 116, 118). Not known in dBm. One naturally silent start came back after 9.8 ms.
  - The feeder still runs dry at times: twice at 5.3 MS/s, once at 5 MS/s after 3.5 s. 18 timed runs of 7 s (`dplay_stat`,
    tone off, 8 of them with both 8812BUs recording) never had under 3.3 ms of samples left. Reproduced by pinning the feeder to
    the CPU that serves the USB 3 receiver's interrupts: 2 of 8 runs dry, its sleep up to 30 ms late, even at SCHED_FIFO. On a
    quiet CPU 0 of 8, sleep at most 0.12 ms. `mt_tone.py` now picks a quiet CPU (`quiet_cpu.py`) and feeds at SCHED_FIFO 60.
  - HDZero goggles lock to the streamed FM video with the sync tip (-40 IRE) or -15 IRE on the carrier; at 5 IRE the brightness
    jumps, at 30 IRE the picture rolls. The offline decoder locks to all of them and likes 30 IRE best, so it can't choose.
  - The goggles also move the whole picture ~0.7 us sideways at times, on a 16-field rhythm. They do it with the 8812BU's video
    too, so it is their decoder's choice. A deeper sync tip (-60 IRE) or fields without half-line pulses don't stop it (results.txt 84-87).
  - A wider span gives the goggles no more contrast and loses the picture (held 98 and 66 % of fields at 2.4 MHz, 0-60 % at 2.7,
    96-97 % at 2.0 in the session before). Best so far: -15 IRE on the carrier, 2.0 MHz, normal sync (video 10).
  - A short receive stream before a playback killed the WF bus once (`0xdead0003`, cold boot), in ~6200 stream starts; cause
    unknown. The TX tools now tune without a stream.
  - What streaming adds comes with the transfers; the repeated waveform's error is mostly the same at each place of
    the pattern.
  - The PDA never finishes a 4-byte transfer: pad to 128 bytes.
  - A program that reads an unmapped address hangs the WF bus: cold boot (2026-12-18, a mailbox word used twice). Run
    `tools/fw_emu.py` before loading a changed DPLAY.
  - **Hazards, each cost a cold boot:** re-arming before the FWDL ring is consumed *and* `0x54000808` [7:0] is `0x25`;
    and unloading with messages pending. A receive stream leaves this DMA direction off (`0x54000208` bit 2).
- An Opus review of this code (read-only) gave the loop reorder, the period cap, stop-on-timeout, late resyncs, the
  1 MHz/n rate caveat (the 1 MHz timer releases other rates in uneven steps) and the I/Q correction; open ideas from it:
  256 precomputed DC words in DLM for a
  ~6-instruction `dac` loop, FSK/FM by feeding the NCO step instead of I/Q, MCU-side interpolation against the
  zero-order-hold copies, and the tone generator's own frequency bins (`fc00` [15:8]).

## Transmit stream, 2026-12-19 (`evidence/2026-12-19-tx-stream/`)

**On air, 5805 MHz, lowest power** (`air-run2.txt`, `ends-air.txt`); the rest measured with the transmitter off (debugfs `tx_dry`). How it works: `docs/streaming.md`; the interface: `driver/mt7921_sdr_ioctl.h`.

- **The 8 s of `MT7921_SDR_TX` is the safety rule of the first tests, not a limit of the card.** Its ring holds 4.9 ms at 5 MS/s, so every longer burst was already
  fed while it played. Only the program's time limit (33 s in 32 bits) and sample count (14 min) stood in the way; now both move on with every block.
- **Measured** (`txdry.txt`; the program's own count and sum against what was written): 15 min at 5 MS/s (4.5e9 samples, past the 32-bit wrap) and 30 s at 5.85 MS/s without a
  gap; 1 min of packets of 1 to 131072 samples with pauses, silence only between them. Sender killed: over within 6 ms (0.4 s at 50 kS/s). The sum doesn't show the order of samples.
- **A thread held up for too long ends the stream** (end 4; it has 2.4 ms or more at 5 MS/s). On a CPU that serves a busy USB 3 receiver's interrupts a sleep
  can last 30 ms, even at real-time priority ("TX", above). The thread runs where the sender may: `taskset` the sender to quiet CPUs. `sdr_tx.py` starts again and counts the cuts.
  The first on-air test (`air-run1.txt`) ended that way in its opening single burst, after 0.09 s, 5805 MHz quiet before; its sender could run on any CPU. Transmitter off, both
  8812BUs recording (`rehearsal.txt`, 2 s single bursts in turns): 7 of 12 cut off on any CPU, 0 of 12 away from the cores with more than 300 interrupts/s. The rest of the
  test went through there too, with 60 s without a gap.
- **After 10 s without a write() the stream ends** (end 6), so a sender that hangs, or a killed one whose child still holds the file, doesn't leave the carrier on.
- **In a gap the transmitter stays on** with the null word; a carrier remains, 32-35 dB under the signal in the on-air tests (-48 dBc in an earlier burst). No receiving until 0.3 s after `TX_STOP`.
- **On air** (both 8812BUs recording, 2 ms frames of `bench.py`): 60.003 s without a break, SNR 23.4-23.7 dB in every 5 s of it and 23.6 dB in a single burst
  before it, QPSK bit errors 1e-5, the only holes the 20 us dips of the re-arming. 224 packets in 10 s: 1546 of 1546 frames received, no break inside a packet, 3.6-4.9 ms
  from `write()` to the air. The carrier moved from +17 to +44 kHz in that minute, so a receiver has to follow it. Quiet from 0.3 s after `TX_STOP`, `close()` and a killed sender.
- **An end by itself (4, 6) left a carrier on, 32 dB under the signal, until `TX_STOP`; fixed.** The program had switched the tone off and pulsed RST_CTRL for
  under 1 us, with the other registers still set. Now it ends with the driver's own list: every register back, then the pulse, 60 us long. Which of the two matters isn't known.
  On air (`ends-air.txt`): three streams whose feeder was held up (end 4) and one with nothing written for 10 s (end 6): from 0.3 s after the end, before `TX_STOP`, 5805 MHz is back at
  -70.8 dBFS and no line above -99.7, as before the first transmission; the signal was at -15.5. Same after a normal `TX_STOP`.
- **`quiet_cpus()` in `sdr_tx.py`**, both 8812BUs recording, transmitter off: 0 of 8 streams of 5 s cut off with it and without it, the ring never under 20477 words with it, down to
  12285 without. So the real-time thread mostly copes by itself; the single burst, fed at the caller's priority, needs it (7 of 12 cut off, above).
- **No timed re-arming any more** (until 2026-12-19 every 1/8 s, a 20 us hole that hits about 3 % of 4 ms frames). It guarded against the PHY switching TX off, whose trigger, the card's own
  receiver, is off during a transmission. Instead the feeder reads the A-die's `0x1a4` (port 1) every 10 ms; bit 5 clear twice, 50 us apart, ends a stream with end 7 and a burst with
  -EIO. Transmitter off (`norearm-dry.txt`): as many late samples as before, and 300 bursts of random length without a failure or a bridge timeout (an alarm can't go off there).
  On air (`norearm-air.txt`, 20 s each, ABBA): without re-arming no dip and no dropout in 2 x 20 s and no false alarm; with it (debugfs `dplay_rearm` = 152, for one play) the dips are
  back. SNR 24.8 dB in both, QPSK bit errors 0 against 1.4e-5, 16-QAM 6e-5 against 1.0e-4. A loss made up with `tx_dry` ended the stream with 7 within 5 ms. A real one hasn't been seen since the receiver is off.
- **Short delay:** `MT7921_SDR_TX_AHEAD` limits how many samples wait when write() takes the next ones, and below 4.3 MS/s the card's ring is filled only as far as 2.4 ms of protection need
  (`evidence/2026-12-19-tx-latency/`, not on air with the limit set). Writes of 2 ms by a writer that always has more, limit 4096, from write() to the DAC at most 7.1 ms at 5 MS/s (56.7 without
  a limit), 10.3 at 2.5 (111.6) and 21.8 at 1 (277.8). Computed from the samples counted, the end checked against TX_STOP's return. 2048 leaves gaps at 5 MS/s.
  With every core busy it needs a SCHED_FIFO writer: 5 minutes at 5 MS/s without a gap; at normal priority 1423 gaps in 30 s, the stream goes on. The feeder may come 3 ms late (`hold.txt`).
- **With every core busy the stream broke off (end 4) after 1 to 13 s**, until the messages to the card followed each other faster (`pace.txt`). The feeder can only wait busily between them. At 125 % of
  the play rate that took 93 % of a CPU at 5 MS/s, and the kernel's fair server then gave the CPU to normal programs for 50 ms. At 150 %, and never slower than at 5 MS/s, it takes 78 % there, about
  44 at 2.5 and 22 at 1. In turns under load, at most 20 s each: 5 of 6 broke off at 125 %, 0 of 6 at 150 %. On air (ABBA, 10 s each) the same signal: SNR 24.0-24.2 dB at both, no QPSK bit error,
  no new line in the spectrum; 19.6 and 19.7 dB at 5.85 MS/s; 30.1 at 1 MS/s (new pace only). SCHED_DEADLINE was no way out: at 5.85 MS/s the feeder needed more than the 95 % it allows.

## TX filter, 2026-12-20 (`evidence/2026-12-20-tx-filter/`)

- **What TX sends passes a 17-tap FIR that can be set:** `0x8300d034`-`d044` (chain 1 `+0x10000`), two taps a word in [10:0] and [26:16], outermost first, the centre one in `d044`; `d030` = `0xd1` is its control
  word. The layout is the MT7996's as in the public w1700k-sdr project (`include/hw/mt7996/phy_cal.h`); n0p/mt7921-re's MT7921 snapshot has values there too. As found all 0 but the centre (0x200 = 1).
- With 0x80 outermost and 0x100 in the centre (sum 0x200, so the null word stays right) the copies beside a +1 MHz tone at 5 MS/s changed, by offset from the centre: -4 MHz -1.2 dB, +6 -2.3, -9 -9.5, +11 -13.6,
  -14 -37.5, -19 -17.0, -24 -5.8 (one burst with, one without, 5805 MHz, lowest power; the tone itself changed by +0.7 dB; `air.txt`, `eval.py`). That fits
  0.5 + 0.5 cos(2 pi 8 f / F) with a filter clock F of about 240 to 265 MHz (0.8 dB rms at 253, without the deep null); in theory it passes everything again at 32 MHz and costs 0.5 dB at 2.5 MHz.
  The copies at +-5 MHz stay: 17 taps at this clock are too short for them.
  A second pair at 5805 MHz (`../2026-12-20-tx-channels/chair.txt`), to the tone, without -> with: -4 MHz -12.4 -> -13.7 dB, +6 -18.1 -> -21.7, -9 -21.8 -> -30.7, -14 -28.8 -> -67.8, -19 -36.5 -> -51.6,
  -24 -42.6 -> -51.1; the same on the other four channels within 1 dB (-14: 2.3 dB). The tone rose by 0.7 dB again, SNR 23.8 dB both ways.
- Set once at bring-up, so sdr-down puts it back. With the transmitter off (`firdry.txt`): still set after tuning across all bands, receiving, a burst, a stream and a killed sender.
  Also after each of six real transmissions. The received noise spectrum
  is the same with and without it (within 0.3 dB at 5805 MHz, 0.6 at 2437, as between two runs without it).
- **The second filter (`0x830076bc` to `0x830077d8`) is no transmit filter:** 9 groups of 8 words, all zero but the main tap, `0x10000000` (1.0) in each group's 4th word. With the main tap halved in all groups
  (2 s at 5805 MHz, `evidence/2026-12-20-tx-2g/cal2g.txt`) the tone falls by 2.0 dB and an image comes up at -9.0 dB (halving only I or only Q: -2.5 and -9.5): one of the two passes through it, not both.
  It probably serves to match I and Q. Put back afterwards; the driver leaves it alone.
- **The PHY's width mode and TX clock divider don't help either** (`evidence/2026-12-20-tx-width/`, a +1 MHz tone of 1 s each at 5805 MHz, lowest power, one run). Digital width class 20, 40 or 80 MHz
  (`0x83081000` [27:24], at 80 with the analog filter `0x160` at 80 too): tone within 1.3 dB, copies within 1 dB (-14: 1.4 dB). Divider by 4 or 8 ([30], [30:29]; it makes Wi-Fi frames 5 or 2.5 MHz wide): the tone
  is gone, only a carrier as weak as the usual leftover stays, though the program played every sample. So the divider doesn't slow the 17-tap filter for us, it cuts the tone generator off.
  All of it went off with the burst as usual.
- **Nor do these** (`modes.txt` there, the same tone, 10 x 1 s, one run): the filter's control word `0x8300d030` without bit 4 or bit 6, the A-die's converter class (`0xb00` [29:24], `0xb04` [28:24] and [7:6], both
  ports) at its 80 MHz codes or halved, and the narrow class codes 4, 5 and 6 of `0x83081000` [27:24], which slow down Wi-Fi frames on the MT7921: tone within 1.2 dB, copies within 2.1 dB of the first normal burst,
  as the two normal bursts differ among themselves (2.1 dB at -14 MHz). Without bit 7 of `0x8300d030` the tone is gone and only the leftover carrier stays. Not tried: the divider switched on while the tone
  runs, and other sources in `0x830ad4d8`; both need a change in the driver.
  **Limit of both tests:** the class codes were written without the pulse on `0x8300c008` [31] (chain 1 `+0x10000`) that takes the class over on the MT7921 (`sdr_filter_mt7961`; Mtk79ICAP does the same). Whether the
  MT7922 needs it is not known, so the classes may not have taken effect.

## Transmit channels, 2026-12-20 (`evidence/2026-12-20-tx-channels/`)

- **5745, 5765, 5785, 5805 and 5825 MHz** may transmit; every other frequency was refused then (`chdry.txt`: 18 tried, transmitter off). No other change: TUNE sets the channel's A-die state as for receiving
  (at 5825 bits [20:0] of port 1's `0xc04` / `0xc08` came from 5805 then; good on air. Since "The top of 5 GHz" they are the vendor's own).
- **On air, 2 s each at the lowest power** (`chair.txt`, 5 MS/s, a tone and `bench.py` frames, driver with the TX filter change; without the filter only 5805 was sent): as good as 5805 on all. Level within 1.3 dB, SNR 23.8-24.9 dB, no wrong QPSK bit in ~245 frames a channel,
  image -43 dB, frequency +25.4 kHz against the receiver at first, +20.5 from the third on, quiet again after each. So the image correction found at 5805 fits; the carrier left over by its null is
  -28 to -35 dB, lowest at 5825. One position, one run.

### 2.4 GHz (`evidence/2026-12-20-tx-2g/`)

- **2422, 2437 and 2452 MHz** may transmit too. 2437 is clear of the Wi-Fi networks at this desk (2412 and 2462 MHz), the others lie at their edges. The switch-on sequence is the same; tuning, streams and bursts
  change between the bands without trouble (`dry2g.txt`, transmitter off).
- **The 5805 MHz null and image correction don't fit:** at 2437 the carrier is at -15 dB and the image at -29 dB to the tone. `cal2g.py` varied null, Q gain and I-to-Q cross term in one 1.8 s tone and took the lowest
  point of the fitted parabolas: null (-1045, -16), Q' = 1.034 Q + 0.003 I. The driver uses these at 2.4 GHz (`sdr_tx_cal`).
- **On air, 2 s each at the lowest power, with this correction made in the samples, not yet by the driver** (`cal2g.txt`): image -43 dB on all three, carrier -42 dB at 2437, -26 at 2422, -30 at 2452, SNR 22.9-25.0 dB,
  every frame received, no wrong QPSK bit, quiet after each. About as good as 5.8 GHz. One position, one run; the power in dBm is not measured.
- **The same with the driver's own correction, after another bring-up** (2 s at 2437): image -43 dB, SNR 23.9 dB, every frame; the carrier is only at -26 dB, so the null is good to about 7 DAC steps from one bring-up to the next.

## The card's own 5 MHz Wi-Fi frames, 2026-12-20 (`evidence/2026-12-20-own-5mhz-frames/`, `results.txt`)

With the vendor firmware and a normal Wi-Fi driver in monitor mode, not SDR mode. The method is n0p/mt7921-re's (notes/03, 07, 10, for the MT7921): MAC tick `0x820b00a0` = 0xa first, then `0x83081000` bit 30 (the
transmitter at a quarter of the clock); off in reverse order. All at 5805 MHz, lowest power, short distance, one run each. The driver part is `driver/mt76-5mhz-frames.patch`,
experimental and not in the default build (`tools/build.sh` says how to add it); it is switched in debugfs (`nb5`).

- **They are clean:** 5 MHz channels next to ours at -35 to -38 dB, error vector about -36 dB in the first symbols (`settle.py`). It reads -32, -28
  and -22 dB at symbols 32, 64 and 128, as calculated for the 4.9 ppm between the two clocks, which the script doesn't follow. Our own samples (SDR TX) can't do that, see "TX filter".
- **The rate can be chosen.** mt76 sends injected broadcast frames at the lowest basic rate; the patch takes the one from the radiotap header, also at 20 MHz with `nb5` off.
- **The card ends its frames about 5 us early, inside the last 16 us symbol** (`ending.py`, measured on the legacy series; what arrived of the HT series fits it). mt7921-re also counts one symbol less on the MT7921 (notes/10)
  and takes it as tail and padding only, which depends on the length. Series that went out whole, with at most 8 bits of the frame in that symbol: 29 or 30 of 30 arrived at an 8812BU in 5 MHz mode; with 22 to 80 bits: 0 to 24.
  So choose lengths that leave only tail bits there: (16 + 8 * bytes with checksum) a multiple of the data bits per symbol. Then 180 of 180 frames arrived, 60 each at 1.5, 3 and 6 Mb/s on air.
- **9, 12 and 13.5 Mb/s on air work too, but some checksums arrive wrong in the last bit or two** (60 frames each, 214 and 1078 bytes, only tail bits in the last symbol): 54, 50 and 47 arrived right, the other 29 with every data bit
  right and only the checksum's last bit (22) or last two bits (7) wrong. The cut is the same there. Probable reason: the decoder needs the tail bits to settle the last bits before them, and the cut spoils the tail; the slower rates get through on their
  stronger code (rate 1/2 against 2/3 and 3/4; 12 and 13.5 also use the denser 64-QAM). A receiver that lets those two bits differ would have had all 180.
- **UDP link, one way, 58 + 2 s** (`link.py`, `live.py`; one packet per frame, no repeats, no error correction, 60 to 1400 bytes, 80 % of what fits with
  450 us between frames, 59 to 73 % of the time on air): 18,231 of 18,248 packets arrived (0.09 % lost), every byte right. Data rate and
  median delay: 1.01 Mb/s and 9.0 ms at 1.5 Mb/s on air, 1.83 and 5.2 at 3, 3.09 and 3.2 at 6; worst delay 12.8 ms.
- **The same link at 9, 12 and 13.5 Mb/s on air, 45 + 2 s, with a receiver that tolerates a checksum wrong in its last two bits** (the check is then 30 bits): 32,027 of 32,109 packets arrived (0.26 % lost), every byte right. 3.98, 4.62 and 4.90 Mb/s
  of data, median delay 2.6, 2.3 and 2.1 ms, worst 5.6 ms. 5, 14 and 15 % of the packets needed the tolerance. Almost all losses are single packets (77 of 82).
- **Both directions on one 5 MHz channel work with one 8812BU at the far end and one next to the MT7922, 39 s** (`two.py`; the far one sends and receives with devourer's `duplex`, switched to 5 MHz after its start). Each direction alone lost nothing (1141 and 500 packets), nor did 251
  round trips on an otherwise idle channel (median 2.2 ms, worst 5.1). With both sending, MT7922 at 6 Mb/s on air and 100 small packets a second back at 1.5: there 0.3 % lost at 40 and at 80 % load (1.54 and 3.07 Mb/s of data); **back 7.5 % lost at 40 % load and 14.8 % at 80 %**.
  Most lost answers were due while the MT7922 was sending, so they had to wait: about one in five of those is lost at either load, as often when the channel then stays free long enough for the whole answer; of those due in a pause 2 to 6 %
  (send times recalculated from the script's seed, good to some tenths of a ms). So the MT7922 sending over the answers is not the main cause; the cause is open, perhaps answers that follow its frame too closely.
- **Answers sent more than once, 7 ms apart, at 80 % load, 36 s:** lost 14.6 % sent once, 2.75 % twice, 0.75 % three times (1200 each). Independent losses would give 2.1 and 0.3 %; with two copies the difference is within chance, with three (9 packets against 4) probably not. The median delay grows from 1.4 to 1.7 ms, the worst from 7 to 20 ms. The price: packets there lost 0.4, 0.7 and 1.3 %.
- **Frames left in the card go out about 20 MHz wide when the mode is switched off.** Seen once: a 1200-byte HT MCS 0 frame (6.1 ms; the standard allows HT frames 5.484 ms, possibly the cause; legacy frames of 7.8 ms went out) blocked the queue, and at the
  switch-off 119 frames followed within 81 ms. The patch now refuses such frames, waits for the queue and, if it doesn't empty, switches the MAC's transmitter off first. **None of this has been tested with
  HT or stuck frames.** Two known gaps: stop the sender first, since frames that come while the mode goes off aren't held back; and if switching the transmitter off fails, the patch only logs it and goes on.
- **The MT7922 can't receive 5 MHz frames in any setting tried:** the clock bits, class codes 4 and 5 of `0x83081000` [27:24] (without the pulse named under "TX filter"), the firmware's sniffer widths 4 (5 MHz) and 5 (10 MHz). 0 of 40 each, while a second 8812BU got 38 to 40. Normally and
  with only the clock bits set it was listening: it took other people's 20 MHz frames (`rx.py ctl`, nothing sent). In the other four settings it took nothing at all, so there it may not have been receiving. The same as on the MT7921. "Only the clock bits" is also the state in which the card sends 5 MHz frames, so ordinary 20 MHz frames still come in then; not tried between frames of our own. So a 5 MHz way back needs another adapter, or SDR mode with a receiver in software.
- **Limits of the patch, from reading it:** only for monitor mode, which it doesn't check: a normal client would send everything at the slowed clock. One card only: its state is kept once for all cards. If the driver resets the card by
  itself, `nb5` still says on although the card is probably back at 20 MHz; the two register words it prints show it. After `nb5_rx` write 0, or the driver refuses every frame. Used on Ubuntu's 7.0 kernel only.
- Not tested: range, higher power, other channels, HT with the right lengths, suspend or a card reset with the mode on.

## MT7921, 2026-12-20 (`evidence/2026-12-20-mt7921/`)

One card: `14c3:7961`, digital die MT7961, in a PC with a Celeron J4125. Receive only.

- **The program runs with four other ROM addresses and another load address** (`0x00915000`; `firmware/sdr_fw.S`, `MT7961`). Power-on
  is BirriaSDR's; the grant hooks and the busy function come from the vendor firmware's code, which is not encrypted on this chip.
- **The LO is port 0's second synthesizer** (`0xca8`, count `0xcac`) for both chains, with the MT7922's formulas. Its tables hold no VCO
  band code, so every tune runs the VCO calibration (BirriaSDR's order). Its result agrees with the vendor's on all 38 channels.
  A tune takes 4 to 18 ms.
- **Where the LO ends** (test build without the band limits, `calfail.py`): calibrated at 2300 to 2660 and 4400 to 6250 MHz, failed at 2200, 2700, 4200 and 6400. A failed one
  sets DONE too and shows only in `0xd74` [31:16], 0 or 0xffff; the low bits are 0x400 at 2.4 and 0x500 at 5 GHz. The next tune is right.
- **40 and 80 MS/s are continuous on either chain, 2.4 and 5 GHz**, 60 s without a gap. 80 MS/s needs the vendor's 80 MHz filter words
  (`sdr_filter_mt7961()`). 160 is refused: the chip is 80 MHz wide. This card has no 6 GHz tables.
- **No zero runs** seen with `0x83000124` [27:24] cleared, as on the MT7922.
- **Both chains at once: 40 MS/s each is continuous** (60 s on each band). RATE0 counts differently: 2 gives 80 MS/s per chain here, 40
  on the MT7922; it is the tap divider itself (3 for 40).
- The PHY's band fields are the MT7922's, without `0x830ad468`, which the vendor firmware leaves 0.
- **Gain, measured with beacons at constant power, no transmitter:** LNA 0..5 = 0, 8.1, 14.1, 19.8, 26.4, 32.2 dB (mean of the chains; 5 from
  chain 0 only). LPF 0..8 about 1.95 dB a step, 9 is 2.0 dB below 0. Within the spread of the MT7922's table, plus a sixth LNA step.
- **The transmit filter registers are there** (`0x8300d030`-`44`, `0x830076bc`-`7d8`): read once with the vendor firmware, never written.
  main's two filter writes are left out on this chip.

## The MT7921 transmits, and a two-way link, 2026-12-25/26 (`evidence/2026-12-26-mt7921-tx/`)

One card, the Celeron J4125's. Off by default: `SDR_TX=1 SDR_TX_FAST=1 SDR_TX_MT7921=1`, for more than the lowest strength `SDR_TX_MT7921_POWER=80`.

- **The MT7922's transmit path works on it**: same tone generator, DC word and switch-on list. Three differences:
  - Its data RAM ends at `0x02058000`, so the ring has 20480 words (writes beyond are lost).
  - Its bus runs at 80 MHz (`0x81026004` [7:2] = 10, under the vendor firmware too): 4.00 or 4.20 M stores/s, settled at each load, so at most 3.95 MS/s. At 160 MHz (4) 6.40 M: 5.85 MS/s without a late sample
    (`dry/run8.log` to `run10.log`). Nothing faster was tried.
  - The A-die shows "on" (`0x1a4` bit 5) on both ports, 1f4 / 074, idle 1d4 / 054.
- **Refills of 1024 words** instead of 2048: the feeder may be held up for 2.4 instead of 2.1 ms at 5.83 MS/s, with packets 1.8 instead of 1.5 (`dry/run13.log` to `run15.log`).
- **Strength:** 0 to 80 are about +9.5 dB here as well (measured beside the card, 0 / 25 / 51 / 80: -41.9 / -38.2 / -36.8 / -32.4 dBFS).
- **The rate matters.** 5.8333 MS/s comes out 66 ppm off (whole 1/256 cycles), 1.4 samples in a packet of 4.2 ms: every long packet was lost. Of the exact rates 5.3333 MS/s, 24 cycles a sample, is the cleanest: broad error inside the packets
  -19 to -22 dB, with 23, 25 or 28 cycles -14 to -16 (`leak-4.txt`). Why is not known.
- **Its leftover carrier is strong** (7 to 10 dB below the packets). A correction with `TX_NULL` measured beside the card made packets worse at a receiver further away (SNR 4/6 against 20/27 dB in one run). Both antenna
  ports sending, each with its own carrier, would explain that; not shown.
- **The offset between the two ends' crystals belongs in the LO, not in the samples.** Turning the samples by 52 kHz moves the leftover carrier off the signal's empty centre carrier onto the first data carriers (78 kHz apart). Taking turns, a fresh start each, right of 250 packets of
  100 and 1500 bytes in three modulations (`leak-8.txt`):

  | Strength | 52 kHz in the samples | 52 kHz in the LO |
  |--:|--:|--:|
  | 51 | 168 and 161, SNR 12/16 and 11/15 dB | 250 and 195, SNR 33/30 and 27/26 dB |
  | 80 | 240, SNR 18/21 dB | 250, SNR 36/35 dB |

  The error of the carriers next to the centre goes from about 0 to -23 dB. Why the stream with 195 lost its fast packets at a good SNR is not known. It also explains why the same settings gave 249 of 250 once (`leak-6.txt`) and a mix on other starts (`leak-7.txt`).

**Two-way link.** The MT7922 sends at 5825 MHz, the MT7921 at 5745, each hears the other with an RTL8812BU; 802.11 frames at quarter clock (5 MHz), 16-QAM 3/4, 100 and 1500 bytes, 50 to 85 % and about 60 % of the air time. Each packet of reports tells the other end its frequency error. Both
senders start at the plain channel, take the first report in full and tune the card (`link/follow.py`, `retune()`); a gap of about 20 ms. Strength 0 on the MT7922.

| Run | MT7921's strength | MT7922 -> MT7921's end | Back | Delay there, 100 / 1500 bytes, median (worst) | Delay back |
|:--|--:|--:|--:|--:|--:|
| `link9a`, tuning itself | 80 | 8259 of 8259 | 1978 of 1978 | 3.2 / 4.6 (6.0; 7 packets during the tuning up to 24.4) ms | 4.1 / 5.9 (6.3) ms |
| `link8f`, fixed 60 kHz | 80 | 8259 of 8259 | 1975 of 1978 | 3.2 / 4.7 (6.2) ms | 4.2 / 5.9 (6.5) ms |
| `link8g`, the same | 80 | 6177 of 6177 | 1477 of 1477 | 3.2 / 4.6 (6.2) ms | 4.1 / 5.8 (6.6) ms |
| `link8h`, the same | 51 | 6177 of 6177 | 1445 of 1478 | 3.2 / 4.7 (6.3) ms | 4.1 / 5.8 (6.3) ms |

- Delay: from the packet's bytes in the sender to its bytes in the receiver's program. The frames are computed in C (`link/wifi_tx.c`, 0.1 to 0.3 ms on the PC, 0.6 on the J4125; checked against numpy to 1 of 32767); numpy took 5 to 9 ms on the J4125.
- **The MT7922's transmitter raises the noise of the 8812BU beside it**, 80 MHz away at 5745 MHz: by 4 to 5 dB on antenna A, 8 on B, at gain 20 and 40 (`own-noise/`, 3 s on air, once). The same with silence as with packets, flat over 16 MHz, without lines, and no change with the
  signal's copies moved beside the channel (6.92 MS/s). The bus at 320 MHz with the transmitter off adds nothing. So it is broadband noise of the analog part, there as long as the transmitter is on; the strength setting is digital and doesn't lower it. It costs the link 5 to 10 dB of SNR
  in that direction.
- **Where the MT7922's analog gain is set is still not known.** Two words that do it on the MT7996 (w1700k's `phy_cal.h`) changed neither the tone nor the noise (`gain/`, once each): the manual gain `0x83007250` / `0x83017250` [27], [26:20] = 4 to 62, and [14:8] of
  `0x8300c000` / `0x8301c000` while sending, 8 to 62 instead of 64. Nor do [6:0] and [22:16] of
  `0x8300c000`, [6:0] of `0x8300c508`, or the vendor firmware's test function 30 (TX_GAIN_CODE, 4 to 44) with its own tone. The strength `0x8300c508` [23:16] is digital only: 0 to 80 changes no steady word of the A-die (`gain1.py`; 0x700 to 0xafc not read).
- **Three minutes** (`link10b`, strength 80): 74018 of 74025 there, 15901 of 17987 back. The way back was poor for the first minute (long packets 13 to 50 %, SNR 28/23, EVM -30 dB) and then at 99.7 % or more, from the moment the MT7921 was tuned and so started again. Two starts before that
  hadn't helped: a poor start, see below. The 7 packets there were lost when the PC's feeder came too late three times within 10 s (end 4), with compilers running; whether they were the reason is not known.
- **The MT7921's transmitter used to start in a poor state now and then, and stayed in it; none in 142 starts since the fix** (`starts/`, strength 80). Poor: EVM -30 dB in the receiver's chip and 8 dB more noise, flat over the 20 MHz recorded, only while the samples change. In about half of the sessions of SDR mode 20 to 70 % of the starts, in the
  others none. *Cause* (`arm-cycle.txt`): **the word that arms the TX path, `0x830ad4d0` = `0x111f1f01`, decides by the CPU cycle at which it is written, modulo 8, against that of the samples.** Its cycle alone sorts 79 of 80 starts; the 44 other steps of switching on and off sort no better than chance. Moving the stores by 4
  cycles within a stream turned poor into good and back 80 of 80 times, by 8 cycles never (0 of 80).
  - *Reading, an inference:* the word starts a clock in the PHY at half the bus rate (160 MHz), and the DC word is taken over without a synchroniser. 4 CPU cycles are 5 bus cycles, so they change the edge. 24 cycles a sample keep the place for the whole stream; other rates walk through all places, which is why 24 is the cleanest.
  - *Fix:* the card's program writes the word, and begins the stream, at fixed cycles (`sdr_fw.S`, "ops"; debugfs `tx_arm`). **Which cycles are clean differs between sessions** (0 1 3 6, 1 2 4 7 or 1 4 6 7: the CPU's clock against the bus), but `tx_arm` 1 was clean in all, by the model because it is the samples' own cycle: 0 of 142 starts poor in 10 sessions with the
    fault, against 44 of 46 at `tx_arm` 5 (`arm-default.txt`). A first default, 3, chosen by counting instructions, was poor in 37 of 60 starts: the emulator's cycles aren't the card's. A poor setting comes out clean in 13 of 216 starts, never the other way round; not understood.
  - One card, one channel, one rate. By the model 1 is clean at any of its four offsets of the clocks; three were met. Not excluded: a session right between two of them. It helps at periods of a multiple of 8 cycles, measured at 24, 48 and 96 (`slow-rates.txt`). On the MT7922 (17 and 25.6 cycles) it changes nothing. Why some sessions have no poor place at all is open. The time of a PHY load only hints at them (`patterns.txt`, `patterns-off.txt`).
  - What didn't help: a first store at a chosen cycle alone, that with the bus clock held, that with GO, the enables, the load pulse and the clock forces repeated at a fixed cycle (`fixed-cycle.txt`). Not the leftover carrier, not the VCO band.
- **One minute with the fix on both ends** (`link13a`): 24518 of 24521 packets there, 5950 of 5980 back, 17 of those 30 lost in the first 2 s; none of 119 reports worse than -35 dB EVM. The run before it (`link12a`) had two poor starts, each ended by the sender starting again when the other end reported the EVM (`link/follow.py`, `renew()`): 5829 of 5981.
  With the last build, 15 s (`link14a`): 6177 of 6177 there, 1456 of 1478 back, 17 lost in the first 2 s. `renew()` stays, for other causes: it starts again with the same `tx_arm`, so it wouldn't help if 1 were poor in some session.
- **Slower rates** (`starts/slow-rates.txt`; the same samples at 24, 48 and 96 cycles, in the same sessions): noise between the signal's copies -20, -36 and -41 dB at a clean place, -13, -19 and -27 at a poor one. From 41 cycles on the program waits in another loop, which reached the store by a path of another length: with the driver before,
  `tx_arm` 1 was the poor place at 48 cycles (-19 dB, 4 of 4 starts). Now both ways are equally long from the last look at the counter: 36 of 36 starts clean at 48 cycles in nine sessions with the fault (all nine of one kind: 7 clean and 3 poor beside 1). In a tenth all eight places were tried: 1, 4, 6 and 7 are the clean ones at 24 and at 48 cycles, so the two ways don't differ by a cycle either. Why 48 cycles are 16 dB cleaner than 24 even at a clean place isn't known.
- **The first seconds of the link** (`link16a` to `link17b`): the way back lost 8 to 18 packets at each start, because the first report's 50 kHz went into the samples and half a second later into the LO; in between the leftover carrier lay on data carriers. The first report is good to 0.6 to 1.6 kHz and now goes into the LO at once: none lost to it in six runs. The
  value is kept for the next start (what a cold card needs, not what a warm one ended with: they differ by about 8 kHz), then no tuning is needed at the start (`link17b`, `link18b`, one run each). `link18a` and `b` ran with the scripts as they are here: only the link's own packets count, the first report needs 5 of them, and the value is
  kept only when a second report agrees, per card and in ppm. 1 to 7 of 1478 packets back are still lost, spread over the run, with the usual EVM: cause open.
- **Where the MT7922's analog gain shows** (`gain/gain4-5.txt`, registers only read, ordinary Wi-Fi packets at five power limits): `0x8300c0e0` and `0x8301c0e0` hold the target in half dB, `0x83007370` [14:8] and `0x83007388` [7:0] and [15:8] a gain index (30 to 42 here), and the A-die has the same index in port 0's `0x5ec` [23:16] and
  [11:4], `0x60c` [23:16] and `0x61c` [23:16]; `0x600`, `0x618` and `0xfa0` change with its range, `0x608` and `0x610` also within one. The index alone doesn't give the power: received at the other end 58.2, 55.0, 58.1, 60.3 and 58.3 at index 30, 34, 35, 36 and 42. In our mode these A-die words are read-outs (or the hardware holds them), they don't set the gain
  (`gain/gain5-1.txt`, `gain6-1.txt`): written with the carrier off (index 52 to 48), all six read back the old value. Port 0's `0x5ec` held our own band table's value (index 59) in one later session and 52 in the others, at the same level. They show 52 in our mode and on the port Wi-Fi leaves idle. The PHY's index and target read 0 during our carrier: Wi-Fi's per-packet power control doesn't run in our mode. What sets the analog gain
  there isn't known.
  - **Wi-Fi's power controller shows at `0x8300c760` to `0x8300c7fc`** (`gain4-6.txt`): `0x8300c7f4` [31:24] the gain index, `0x8300c77c` [2:0] its range, `0x8300c7c0` [31:24] the target in half dB. In our mode they read 0, and the tables below them (174 words with those of chain 1, `power-tables.txt`) are empty.
  - **Filling them doesn't help** (`gain7-2.txt`): with Wi-Fi's values in all 174, the manual index `0x8300c000` [14:8] = 8, 16, 24 or 30 gives the same level within 0.2 dB, twice. `0x8300c700`, which hydraSDR lists among its TX words, doesn't follow Wi-Fi's power. Other projects for these chips (looked through on 2026-12-26) have no analog TX gain for them either.
  (Corrected on 2026-12-26: this said that our bring-up writes the 52 and that these words probably set the gain.)
- The MT7922's LO moved by 65 kHz in 100 s of sending (-17 to -82 kHz, slowing down), close to the 100 kHz the driver allows.
- The J4125 at full clock (`performance`) instead of `schedutil`: at most 0.2 ms less delay.
- One place, each run once. Not measured: other places and distances, moving ends.

## The top of 5 GHz, 5805-5945 MHz, 2026-12-20 (`evidence/2026-12-20-5ghz-top/`)

For analog FPV, whose channels go up to 5945 MHz.

- **The MT7922 changes VCO between 5805 and 5825 MHz.** The codes in port 1 `0xc04` / `0xc08` [31:21] fall with frequency on both: 1355 / 1374 at 5180 to
  1105 / 1125 at 5805, then 1769 at 5825 and on the same line 1686 at 5955 (0.64 a MHz between them, 0.65 from 5955 to 5975). `0xc00`, `0xc10`, `0xc3c`, `0xc64`, `0xc70`
  and `0xcc8` change with it and are the same or nearly so at 5825 and 5955.
- **The driver interpolated across that**, so it had no lock where it wrote codes of neither VCO: with those codes the card's own line (5800 or 5840 MHz) is gone at 5810, 5814, 5830, 5835,
  5845 and 5850 MHz and the floor 2 to 7 dB lower (`mt7922.txt`, "old codes"). 5825 itself was right. Now the lower line goes on up to 5815 and the upper one, from 5825 to 5955, holds above.
  Where between 5805 and 5825 the vendor changes over is not known.
- **5816-5924 MHz uses the registers of 5825**; the vendor firmware was never read between 5825 and 5955. 5845-5885 are refused by mt76 itself (`mt7921_regd_channel_update()`, the firmware's
  `clc_chan_conf` bit 0), also under NL, whose rule goes to 5875.
- **The MT7921 needed only a higher limit:** it calibrates its VCO at every tune, and no register differs between 5805 and 5825 MHz.
- **The LO is right at 22 of 24 centres on the MT7922 and at all 24 on the MT7921,** 5790 to 5945 MHz, chain 0, 40 MS/s: the card's own lines at n x 40 MHz show within 0.2 kHz of their place
  (`mt7922.txt`, `mt7921.txt`). On the MT7922 they are weak from 5880 MHz up (1 to 5 dB over the floor; some show by their place more than by their level) and not found at 5905 and 5935; a second run found them there too (`signal.txt`). The floor
  stays within 2.2 dB on the MT7922 and 0.9 dB on the MT7921.
- **With a real signal** (`signal.txt`), analog video at 5806 MHz: on both cards its sync tip lies at -2.92 MHz from every centre, 5795 to 5815 at 40 MS/s and 5795 to 5835 at 80 MS/s on both chains, as on two
  RTL8812BUs (-2.88 to -2.98). With the old codes the MT7922 hears nothing of it at 5810 and 5814 MHz (-38.5 and -36.1 dBFS against +1.6 and +2.2). 5855 to 5945 MHz streams without a gap at 40 and 80 MS/s.
- **Transmitting at 5825 MHz** now gets the vendor's own low bits of `0xc04` instead of 5805's. On air no difference (`tx5825.txt`, new, old, old, new, 1.5 s each, lowest power): level -29.9 / -29.5 / -31.6 / -30.8 dBFS,
  SNR 20.6 / 20.7 / 20.6 / 20.1 dB, no QPSK bit error, quiet after each. With both values the level is 8 to 10 dB lower and the leftover carrier 14 to 16 dB stronger against the tone than in "Transmit channels"; why is not known.
- **Not shown:** a real signal above 5850 MHz and its level against an 8812BU. (The drops at the end of `mt7922.txt` and `mt7921.txt` are `top5.py`'s own pauses between reads.)

## Receiving on another channel while the card sends, 2026-12-25 (`evidence/2026-12-25-isolation/`)

MT7922 sending at 5805 MHz (1.6 MHz wide, 0.6 s a burst, once each, 21:35), two RTL8812BUs beside it on another channel, 20 MS/s (`air.txt`; `rehearsal.txt` is the same with the transmitter off). Noise floor during the burst against just before:

| Receiving at | Receiver 2 (closer), gain 0 / 20 / 40 dB | Receiver 8, gain 0 / 20 / 40 dB | At gain 40, sent at +6 dB: receiver 2 / 8 |
|:--|--:|--:|--:|
| 2437 MHz | +0.2 / 0.0 / +0.1 dB | +0.1 / 0.0 / 0.0 dB | +0.1 / +0.1 dB |
| 5180 MHz | +0.3 / +2.1 / +2.1 dB | -0.1 / +0.2 / +0.2 dB | +2.0 / +0.4 dB |
| 5500 MHz | +0.4 / +4.3 / +4.9 dB | 0.0 / +0.4 / +0.8 dB | +5.0 / +0.7 dB |
| 5700 MHz | +0.5 / +3.4 / +2.9 dB | +0.1 / +1.7 / +1.8 dB | -0.2 / +1.6 dB |

- **At 2437 MHz nothing to see** beyond the scatter of the rehearsal (up to 0.7 dB, once 1.2). **Within 5 GHz** the closer receiver's floor rises by 2 to 5 dB at gain 20 and 40, the other's by up to 1.8. More distance in frequency didn't help steadily (5500 was worse than 5700 MHz at receiver 2), more distance between the antennas did.
- The owner wants both directions on 5 GHz, at least four channels (80 MHz) apart. The closest pair measured here is 105 MHz apart; 5745 and 5825 MHz, both allowed for sending, are exactly 80.
- No sample was at the limit. 6 dB more power didn't raise the floor further; why is not known. At 5700 MHz it even fell back at receiver 2, which could be the start of overload.
- Not measured: how well weak signals are received meanwhile (only the noise was looked at), the other way round (sending at 2.4 GHz), a receiver further away, other gains.

## Carrier over time, and stronger than before, 2026-12-25 (`evidence/2026-12-25-drift-strength/`)

MT7922 on air at 20:43, 5805 MHz, once, two RTL8812BUs at 0 dB of gain (`air.txt`, `snr.txt`).

- **The carrier didn't drift over 2 minutes of idling** (within one start; longer, or from start to start, was not looked at here). Calibrated with receiver 2, 0.25 to 0.36 DAC steps were left there over 2 minutes, 0.7 to 0.8 after a burst of 7.4 s.
- **But a calibration is right only where it was measured.** Receiver 8 saw 3.5 to 3.7 steps the whole time (3.0 after the burst). So part of the carrier reaches the air by another way than the signal, and the two add up differently from place to place (inferred). Calibrate with the receiver that matters, or where it will be.
- **Up to +6 dB with full samples there is no sign of the transmitter distorting**, judged by receiver 8 (a 1.6 MHz wide signal at 7.5 MS/s, 1 s each, once):

| Level | Receiver 8: SNR, spread beside the band | Receiver 2, 9.5 dB closer |
|:--|--:|--:|
| 0 dB | 32.9 dB, -42.1 dB | **38.4 dB**, -42.5 dB |
| +3 dB | 36.7 dB, -42.7 dB | 37.0 dB, -42.5 dB |
| +6 dB | 37.8 dB, -42.8 dB | 33.5 dB, -39.5 dB |

- Receiver 8 hears a better signal with more power: probably the carrier doesn't grow with `TX_GAIN` and so matters less (inferred, not measured). Receiver 2 gets worse from +3 dB (-13 dBFS) on, most likely its own limit, as receiver 8 sees none of it. The session stopped there by itself; **+9.5 dB with full samples is still not tested**, and needs a receiver further away.
- 38.4 dB is the best SNR so far; the same signal had 34.6 with the first version of the sleeping feeder and 37.2 with the old one, in other sessions.

## Sending at the highest rate, the carrier, and levels, 2026-12-25 (`evidence/2026-12-25-tx-tool/`)

MT7922. What `tools/sdr_tx.py` and `tools/tx_null.py` do; checked on the PC, with the transmitter off, and on air at 19:34 (`air.py`, 11 bursts at 5805 MHz, nothing above the lowest power step; `air.txt`, `air-eval.txt`, `air-bleed.txt`).

**On air** (receiver on bus 2 at 0 dB of gain; the other, at 20, was overloaded by all but the three weakest):

| Burst | SNR | First copy |
|:--|--:|--:|
| 7.5 MS/s, old feeder, two bursts | 29.3 / 29.2 dB | -20.6 dB |
| 7.5 MS/s, **sleeping feeder**, in turns with it | **25.8 / 26.4 dB** | -20.7 / -20.6 dB |
| 5 MS/s, old / sleeping feeder | 33.5 / 32.5 dB | -17.8 dB |
| 5 MS/s brought to 7.5 (sleeping) | 29.5 dB | -25.0 dB |
| 2.5 MS/s brought to 7.5 (sleeping), 0 dB | 34.6 dB | -31.9 dB |
| the same, -10 / -20 / -30 dB (second receiver) | 29.1 / 19.5 / 11.9 dB (27.7 / 18.9 / 11.2) | -31.8 / -31.6 / -28.9 dB |

- **The sleeping feeder made the signal worse in this session; fixed since and confirmed on air** (next section). The converted signals were sent with it, so they should do better now: 33 and 37 dB before with the old one.
- **The levels are right:** the tone came at -9.7, -20.4 and -30.9 dB. What limits weak signals is mostly what is left of the carrier: about 1.6 DAC steps in all four bursts, against 5.8 steps of signal at -30 dB (calculated from the tone).
- **`tx_null.py`** found I +3.9, Q -2.8 steps and brought the carrier from -30.3 to -46 dB against the tone; in the bursts after it, it was at -44 to -39, so it drifts within half a minute or depends on the signal (not known).

- **`sdr_tx.py` brings every signal to 5.5 MS/s, or 7.53 with `SDR_TX_FAST=1`** (at most; a simple ratio, 2.5 becomes 7.5). The filter passes 84 % of the signal's own rate, flat to 0.01 dB with the roll-off of the held samples taken out, and puts the copies 65 to 68 dB down (`convert.txt`); what
  the hold itself leaves, -30 dB for 1.6 MHz at 7.5 MS/s on air before, stays. It takes about 40 % of a CPU at 7.5 MS/s. `--as-is` sends at the rate given.
- **The carrier:** `MT7921_SDR_TX_NULL` adds an offset to everything sent, silence included, until sdr-down. `tx_null.py` measures it with an RTL8812BU: 1 s of tone, then 0.4 s to check. On the recording of the calibration before (`oldcal.txt`) it finds I -0.3, Q +8.4 steps against -0.6, +8.0 then: good to about half a
  step, as the reading varies by 1 dB within a tone.
- **Is the channel free?** At 0 dB of gain an 8812BU's own noise within 4.5 MHz is at -65 to -67 dBFS; the analog video transmitter of that day lifted it to -39 (`busy.txt`). `tx_null.py` sends nothing above -60, with others there on more than 5 % of the time, or with a receiver that loses samples or hears nothing.
- **Levels:** `--db` from +9.5 down. Above 0 it is `TX_GAIN`, tested to +9.5 dB with samples up to a quarter of full scale (128 DAC steps), with full ones to +6 (section above). Below 0 smaller samples: at -30 dB 6 DAC steps rms are left. What that does to the SNR isn't measured.

## The feeder sleeps, 2026-12-25 (`evidence/2026-12-25-feeder/`)

MT7922, transmitter off. The stream's thread queues 60 messages with one doorbell and sleeps until the next group is due, instead of waiting busily between single ones.

| | One by one | Sleeping |
|:--|--:|--:|
| CPU at 5 / 5.85 / 7.5 MS/s | 84 / 86 / 78 to 90 % | 14 / 16 / 18 to 19 % |
| The same with a busy loop on every CPU, 5 / 7.5 MS/s | 86 % / not measured (cut about once a second) | 17 to 19 / 24 to 26 % |
| 60 s at 7.5, 7.53 and 5 MS/s with that load | not run | no cut, none late |
| 240 s at 5 (bus 160 MHz) and 7.5 MS/s (320 MHz) | at 7.5 no cut in 2 of 3 runs, one of them with the 16-word messages | no cut, none late |

- **The card sets the pace at 7.5 MS/s**, with both feeders: a message takes it 800 ns, so it can take 133 % of that rate, and all bursts on air so far had their messages back to back (calculated). So the signal should be the same there. **Wrong, see the next point.**
- **On air with messages of two buffers, 20:22: 29.0 / 28.9 dB against 29.3 / 29.2 with the old feeder**, four bursts of 7.5 MS/s in turns (`evidence/2026-12-25-tx-tool/air2.txt`, `air2-eval.txt`, pictures `hits.png`, `waterfall-feeders.png`). The strong hits are gone. What is left are 0.2 to 0.4 dB. 5 MS/s wasn't sent again.
- **The first version was worse on air: 25.8 / 26.4 instead of 29.3 / 29.2 dB at 7.5 MS/s, 32.5 instead of 33.5 at 5** (`evidence/2026-12-25-tx-tool/`), and QPSK has bit errors (7e-5), which it never had. The extra error is in few, strong hits: the worst 0.1 % of the symbols hold 19 % of it, 5 % with the old
  feeder (`air-where.txt`). Cause below.
- **Why, and the fix** (`timing2.txt`, transmitter off, 70000 to 110000 samples a setting): with several messages queued a few stores came through up to 19 cycles late, a whole sample at 7.5 MS/s; one by one never more than 7. It goes away when the host's DMA fetches 1 or 2 descriptors ahead instead of 4 (`0xd4640` [7:0]), but then 7.5 MS/s
  runs dry at once, **and when each message is two buffers of 4 words, which costs no speed.** So the feeder does that now. The burst size of the DMA (`0xd4208` [5:4]) changes nothing. A chunk takes the card 190 to 198 us either way. Presumably it moved as many messages in a row as it had fetched, up to 4 (inferred: 19 cycles are 3 to 4 messages). At 7.5 MS/s the store can't be timed this way.
- **The 16-word messages for a busy PC are gone again** (`sdr_dplay_wide`, in the driver for two hours): nothing left for them to do, and at 7.5 MS/s they come close to where held-up stores pile up (calculated).
- **What doesn't work:** groups of 8 run dry at 5.85 MS/s, a pace of 120 % at 7.5. A group's time has to be counted from the last one's, not from now: otherwise every late wake-up adds up.
- **How long the thread may be held up** (`evidence/2026-12-25-feeder-margin/`, transmitter off; it was stopped on purpose every 200 turns): 2.2 ms at 7.5 MS/s and 3.3 at 5, every time (`stall.txt`: 61 and 63 stalls). Before, 1.7 ms went well (42 of 42) and 2.0 not always (3 cuts in 40; `stall-first.txt`). The program reports its position every 4096 samples; the driver now works out from the clock how far it is in between. The estimate must not
  run ahead, or samples not yet played are overwritten: it takes the earliest of the last 64 to 128 reports and a clock that isn't adjusted. A clock up to 1000 ppm fast did no harm, 4000 ppm did, and the sum at the end showed it (3 s each, once, without stalls; the sum is only compared at a planned end). Chunks of 1024 instead of 2048 words run dry at 7.5 MS/s (`stall-first.txt`). As merged (`check.txt`): 11 min at 7.5 MS/s, 1 min of packets with pauses, 30 s each with a busy loop on every CPU: no cut, every sum right.
- **Single bursts** (`MT7921_SDR_TX`) are fed at normal priority and broke off in 3 of 4 tries with load, with either feeder: use a stream.
- **5.85 MS/s at 160 MHz has no time to spare:** a store takes 20.8 of the 21.9 cycles, so stores held up by messages may pile up from about 5.5 MS/s on (calculated). None was more than 16 cycles late; less than that the count doesn't show.

## The play loop in the driver, 2026-12-25 (`evidence/2026-12-25-play-loop/`)

What came of the next section, and how to use it. MT7922. The signal quality is from the bursts there, with the same program image (SHA256 `7591bd73`); the driver around it was checked with the transmitter off only.

| Stream | Before | Now, bus 160 MHz (default) | Now, bus 320 MHz (`sdr_tx_fast=1`) |
|:--|--:|--:|--:|
| 5 MS/s, SNR on air | 24.7 dB | 27.1, 27.2 dB | 34.3, 34.2 dB |
| 7.5 MS/s, SNR on air | not possible | not possible | 29.4 dB |
| 1.6 MHz wide signal: SNR, first copy | not measured | not measured | 37.2 dB, -30.0 dB from 6.7 MHz on (sent at 7.5 MS/s) |
| Highest rate | 5.85 MS/s | 5.85 MS/s | 7.53 MS/s |

- **What was wrong:** the program looked at the clock every 4 cycles, so every sample was up to 4 cycles late, and it did a block's work in one go at its start. Both are gone.
- **What still limits it:** messages from the PC hold up single samples on the chip's bus (5 to 11 cycles). They can't be shorter than 8 words, as the card takes only about 1.25 M messages a second.
- **What to do for a clean signal:** send narrow signals at the highest rate; measure the carrier null after every start of SDR mode (it moved by up to 9 DAC steps, which costs 9 dB at 5 MS/s); check that the channel is empty.
- **Not known:** hours at 320 MHz, receiving at 320 MHz, a second card, the MT7921 (its image has the new loop too, but it doesn't transmit), and 480 MHz, which was never tried.

**Checked with the transmitter off** (`run.sh`, `check.py`; `check-3.txt` is the final code): 41 of 41 checks passed, 18 without the overclock and 23 with it, on one card, one SDR session for each mode.

| | Bus 160 MHz | Bus 320 MHz |
|:--|:--|:--|
| Streams of 3 s from 50 kS/s to the highest rate | no sample late | no sample late |
| 240 s without a break | 5 MS/s, 1.2 G samples, none late | 7.5 MS/s, 1.8 G samples, none late |
| 20 s at the highest rate with other programs on every CPU | no cut | no cut |
| Bursts, rates too high or too low refused, sender killed, receiving afterwards | as it should be | as it should be; the bus back at 160 MHz each time |

- **What the checks found on the way.** A single burst at 7.53 MS/s ran dry after 5.4 s (`check-1.txt`): bursts are fed at normal priority, so they stay at 5.85 MS/s. A 240 s stream at 7.5 MS/s was cut three times (`check-2.txt`; by the kernel log within 3 s, while the PC had
  other work): the feeder needs 90 % of a CPU there, and the kernel most likely took it away for the other programs (docs/quirks.md). With a busy loop on every CPU it was cut 10 times in 11 s; now, with 16 words a message whenever time is short, not in 2 x 14 s and 20 s (`load.txt`).
- *(Replaced the same day: "The feeder sleeps", above.)* **The price of that isn't measured:** with 16 words a message the worst samples are held up about twice as long, so the signal is probably a little less clean while the PC is busy. On a quiet PC it happened 3 times in 14 s. It works at every rate and without the overclock too.
- One of these streams had a gap of silence (`load.txt`): the sending program was late, which no feeder can cure.

## Past 6 MS/s: DMA and the bus clock, 2026-12-25 (`evidence/2026-12-25-bus-clock/`)

MT7922, transmitter off in every run except "On air" at the end. Question: can the DC word `0x8308fc08` take more than the ~5.9 MS/s of "Toward 5-10 MS/s" above? **Yes, with the bus overclocked: 8.4 M stores/s
at 320 MHz, and a dry stream of 7.5 MS/s for 15 s. 10 MS/s stays out of reach.** On air the faster bus makes 5 MS/s cleaner by 2.7 dB. With the first loop 6.5 and 7.5 MS/s were worse than 5; a new loop ("The loop, again") plays 7.5 MS/s without a late sample: 29 dB SNR on air, and 34 dB at 5 MS/s.

- **DMA hardly helps** (`pda.txt`). The download agent writes the PHY's filter words in about 150 ns each (19.1-19.5 cycles of 128 MHz) against 162.5-168.8 ns for the processor, and data RAM in about 2 cycles. So two
  bus masters meet nearly the same limit, 6.7 M words/s. They do land: every changed word read back right. It can't feed the DC word anyway: it always counts its address up, into the
  registers after it, `0x8308fc20` (TX path) included. The core has no DMA engine of its own (`$MSC_CFG` bit 1 = 0). Not tried: the ROM's AXI DMA at `0x80010000`; it would meet the same bus (inferred).
- **A second chain doesn't help** (`stores.txt`): stores to both chains' DC words add up, 43.2 cycles for the pair.
- **The bus clock is `0x81026004` [7:2] = D: 960 / (D + 2) MHz**, 160 as found (D = 4; the field reads 4 under the vendor firmware too). The card's frequency meter `0x80020100` (layout from w1700k-sdr's MT7996 notes; source 0 is this bus,
  source 1 the crystal, 39.98 MHz read) follows it at ten settings from 48 to 320 MHz within 0.05 MHz. The processor stays at 128 MHz. n0p/mt7921-re (notes/03) saw no effect of this field on the MT7921's capture rate.
- **A PHY store takes 14.6 bus clocks + 71 ns** (`fit.txt`, ten clocks, worst miss 3.7 ns), a load 20.1 + 124 ns. Registers of the DMA block need 8.0 clocks and SYSRAM stores 4.0, with nothing fixed. So the 71 ns belong to
  the way into the PHY, probably its own clock (hypothesis); what sets them is not known. They alone cap the DC word at 14 MS/s.

  | Bus | PHY store, processor | Stores/s | PHY word, PDA |
  |:--|--:|--:|--:|
  | 160 MHz (vendor) | 162.5 ns | 6.2 M | 152 ns |
  | 192 MHz | 148.4 ns | 6.7 M | 140 ns |
  | 240 MHz | 131.2 ns | 7.6 M | 125 ns |
  | 320 MHz | 118.7 ns | 8.4 M | 110 ns |
  | 480 MHz (calculated) | 101 ns | 9.9 M | |

- **192, 240 and 320 MHz ran without a fault for 15 s each** (`raise-*.txt`, `soak-*.txt`): 694, 752 and 708 rounds in which the PDA changed 70 PHY words, all read back right and put back right; no driver or PCIe error;
  all timings back to the old values at 160 MHz; sdr-down 0 failed, Wi-Fi back. One card. 480 MHz, the only step left, was not tried.
- **Streams with the transmitter off** (`stream.py`, main's stream code with the rate limit raised, `stream.patch`; the sum of the words played checked every time):

  | Bus | Loop unpaced, no transfers | Highest stream that held | Next one tried |
  |:--|--:|:--|:--|
  | 160 MHz | 5.93 MS/s | 5.85, 4 s | 6.1 falls behind |
  | 240 MHz | 7.27 / 7.52 | 6.9, 3 s | 7.0 falls behind |
  | 320 MHz | 7.52 | 6.5, 3 s | 7.0 falls behind |
  | 320 MHz, loop unrolled | 8.42 | 7.5, 15 s, 112 M samples | 7.75 held 2.5 s; 8.0 runs dry |

  - **From 240 MHz on the program's own loop is the limit**, 17.0 cycles a sample at 240 and at 320 MHz. (17.6 in one session at 240 MHz; why is not known.) Eight samples in a row, with the worst lateness noted once in eight, bring it to
    the bus's own limit: 6.15, 7.62 and 8.42 MS/s at 160, 240 and 320 MHz. `fw_emu.py` passes. It is in `stream.patch`, not in the driver.
  - **Then the PC is the limit.** The feeder thread takes 90-94 % of a CPU at 7.5 MS/s. At the pace of 150 % one of two such streams ran dry, after 8 s; at 200 % 15 s without a gap; at 250 % one gap, as `write()` came late.
    The PC had other work meanwhile (load average 12 at the end). **16 words a message instead of 8 take 74 instead of 90 % of a CPU, and 8.0 and 8.2 MS/s then held for 3 s** (`air-dry.txt`); 32 words ran dry at 8.2. What 16 do to the
    signal isn't known at 320 MHz (at 160 MHz and 5 MS/s they cost 2 % EVM). A profile (perf) shows the thread mostly in its timed wait between messages and in reading the card's index, hardly computing: a second thread would gain little.
  - **More samples are late:** 0.54 % by more than 125 ns at 7.5 MS/s, at worst 0.54 us, against 0.002 % at 5 MS/s. That is 22 in each block of 4096, probably in a row after the block's own work (inferred). At 160 MHz and 5.85 MS/s the
    unrolled loop had 0.17 % against 0.04 % before (one run each, cause not known). Stores that wait behind a transfer on the bus come on top and don't show.
- **On air** (`air.py`, `air.txt`, `air-eval.txt`): owner's OK, once, 4 x 2 s at 5805 MHz, chain 0, lowest power, unrolled loop, pace 200 %, 8 words a message; two RTL8812BUs at 5800 MHz, 20 MS/s. All samples sent, 5805 MHz quiet after each.

  | Stream | SNR, bus 2 / bus 8 | QPSK bit errors | Typical in a block / its worst 32 samples | Error power from the bad samples |
  |:--|:--|:--|:--|:--|
  | 5 MS/s, bus 160 MHz | 24.7 / 24.2 dB | 0 | 24.5 / 20.6 dB | 1 % |
  | 5 MS/s, bus 320 MHz | **27.5 / 26.9 dB** | 0 | 27.5 / 22.0 dB | 2 % |
  | 6.5 MS/s, bus 320 MHz | 20.6 / 20.4 dB | 1.3e-3 | 23.2 / 2.7 dB | 47 %, 64 samples |
  | 7.5 MS/s, bus 320 MHz | 15.8 / 15.7 dB | 4.4e-3 | 21.5 / -1.7 dB | 76 %, 384 samples |

  - **The faster bus makes the 5 MS/s signal cleaner** by 2.7 dB on both receivers; 64-QAM bit errors 2.2e-3 -> 1.1e-4. Probably because a transfer holds up the DC stores for a shorter time (inferred). One burst each, not in turns.
  - **At 6.5 and 7.5 MS/s the start of every block of 4096 spoils it**: there the program does the block's work beside the samples and falls behind. That is where the late samples are. Without them 7.5 MS/s would be at about 21.5 dB.
  - The adapters see the same bursts, so they confirm the measurement, not that it repeats.
- **Beside the band** (`bleed.py`, `bleed.txt`, `bleed.png`; the data part of the same bursts). The repeating pattern is the held samples: a copy of the signal at every multiple of the sample rate, with a notch in the middle.

  | Stream (its band) | First copy, all of it | It starts at | Right beside the band |
  |:--|--:|--:|--:|
  | 5 MS/s, bus 160 (3.1 MHz) | -18.0 / -17.7 dB | 3.4 MHz | -26.7 / -26.7 dBr |
  | 5 MS/s, bus 320 (3.1 MHz) | -17.9 / -17.6 dB | 3.4 MHz | -29.7 / -29.7 dBr |
  | 6.5 MS/s, bus 320 (4.1 MHz) | -19.8 / -19.5 dB | 4.5 MHz | -24.6 / -24.4 dBr |
  | 7.5 MS/s, bus 320 (4.7 MHz) | -20.9 / -20.4 dB | 5.2 MHz | -24.9 / -25.1 dBr |

  - The bus clock doesn't change the copies, only what lies between them: that shelf is the error by late samples, 3 dB lower at 320 MHz. At 6.5 and 7.5 MS/s the block starts raise it again.
  - **A higher rate helps most if the signal stays as wide as it is:** 3.1 MHz sent at 7.5 MS/s should have its first copy at -23 dB, from 5.9 MHz on (calculated: hold and the 17-tap filter at 250 MHz; the same sum gives 1.5 to 2.5 dB too much for the measured ones).
  - The second copy at 5 MS/s: -34 dB. For the other rates `bleed.txt` can't tell: beyond about -11.5 MHz the receiver folds in the copy from above the carrier. The dip at -5 MHz is the receiver's own.
- **The loop, again** (`loop.patch`, `budget.py`, `timing.py`; in the driver only as a patch). What spoiled the first on-air bursts, by least squares of the symbol errors:
  - The start of the block at 7.5 MS/s: the first 64 samples 12.5 cycles late on average (their true place in the block; the table above counted it from the first frame).
  - **Jitter on every sample, about half of the error at 5 MS/s** (55 % at 160 MHz, 47 % at 320; another 30 % is not explained): the program looked at the cycle counter every 4 cycles, so 1.2 cycles rms. A leak of the carrier, 2.5 steps in I and -2.7 in Q: another 1/8 to 1/4.
  - New: the wait is a computed jump into a row of nops, so a sample goes out on its cycle; the block's work is spread over its first 23 samples; less of it.
  - The jump is a `ret`: a `jr` is 2 cycles faster whenever it goes where it went last (all of 23,000 samples logged), which put one sample in five early at 5 MS/s.

  | Transmitter off, bus 320 MHz | Loop of the bursts above | New loop |
  |:--|--:|--:|
  | Jitter, 5 and 6.5 MS/s (a test build notes the time of every store) | 1.2-1.5 cycles (from the air) | **0.29** (what rounding to a cycle gives) |
  | Late samples at 7.5 MS/s | 0.54 % | **0** of 22.6 M |
  | Worst at 7.5 MS/s | 0.54 us | 0.12 us |
  | 8.0 MS/s | ran dry | held 3 s, none late |

  - The exact wait needs 17 cycles a sample, so it just covers 7.5 MS/s (17.07); above that the jitter is about 1.8 cycles. Shown at 7.083 MS/s with a log that costs one instruction, which leaves the same room.
  - A review found that a finite play more than 65 ms late would have jumped to a wild address: the wait is a signed 32-bit number of 1/256 cycles. Now a play ends once it is 33 ms late; `fw_emu.py` has the case.
- **On air with the new loop** (`air2.txt`, `air2-eval.txt`, `budget-after.txt`, `bleed2.txt`, `bleed2.png`): owner's OK, 6 x 2 s, same place and power, carrier corrected in the samples. All sent, none late.
  - **An analogue video transmitter (50 Hz fields, 5803-5809 MHz) was on the channel all the time**, 22 dB below the signal at one receiver and too strong at the other. So no clean SNR; `air.py` didn't notice and now stops at that. Parts of the error that go with the samples can still be told apart:

  | | Before | Now |
  |:--|--:|--:|
  | SNR as received, 7.5 MS/s | 15.8 dB | 20.9 dB, with the interference |
  | SNR as received, 5 MS/s, bus 320 MHz | 27.5 dB | 27.5 dB in the first burst (best 5 % of frames 30.0), 23.6 in the second, with the interference |
  | Mean lateness by place in the block, 7.5 MS/s | -22.8 dB | -51.6 dB |
  | Carrier, all bursts | -34 to -35 dB | -50 dB or less |
  | Jitter on air, 5 MS/s, bus 320 MHz | 1.2 cycles | 0.7-0.8 |
  | Jitter on air, 5 MS/s, bus 160 MHz | 1.8 cycles | 1.6-1.7 |
  | Jitter on air, 7.5 MS/s | 2.2 cycles | 0.9 |

  - What jitter is left is not the program's (0.29): probably transfers from the PC that hold up the stores, as it is twice as large at 160 MHz (inferred).
  - **3.1 MHz wide at 7.5 MS/s: the first copy is at -24.7 dB and starts 5.9 MHz from the carrier**, instead of -18.0 dB from 3.4 MHz at 5 MS/s.
- **The same six bursts on a quiet channel** (`air3.txt`, `air3-eval.txt`, `budget3.txt`, `bleed3.txt`, `bleed3.png`, `waterfall.png`): owner's OK. All sent, none late, -69.5 dBFS before and after.

  | Stream | SNR, bus 2 / bus 8 | First loop | First copy, bus 2 |
  |:--|--:|--:|--:|
  | 5 MS/s, bus 160 MHz, first | 27.1 / 26.8 dB | 24.7 / 24.2 | -18.0 dB |
  | 5 MS/s, bus 160 MHz, again | 27.2 / 27.0 dB | | -17.9 dB |
  | 5 MS/s, bus 320 MHz, first | **34.3** / 31.5 dB | 27.5 / 26.9 | -17.8 dB |
  | 5 MS/s, bus 320 MHz, again | **34.2** / 33.8 dB | | -17.8 dB |
  | 7.5 MS/s, bus 320 MHz | **29.4** / 28.8 dB | 15.8 / 15.7 | -20.7 dB |
  | 7.5 MS/s, bus 320 MHz, 3.1 MHz wide | 33.2 / 32.8 dB | | **-25.2 dB, from 5.9 MHz** |

  - The bus at 320 MHz gives 7 dB at 5 MS/s in both pairs on bus 2, 4.7 and 6.8 dB on bus 8. 256-QAM at 7.5 MS/s: 3.7e-3 bit errors.
  - Left at 5 MS/s and 320 MHz: jitter of 0.6 cycles rms makes up about half of the error on bus 2 (32 % on bus 8, where a carrier leak adds 29 %), about 40 % is not explained; 0.29 cycles of it is the rounding to a cycle, which a rate that divides 128 MHz doesn't have (5.12 MS/s was no better, below). The first 32 samples of a block hold 6-9 %.
- **To look at** (`air4.txt`, `studio-7.5MSps.png`, `studio-5.12MSps.png`): owner's OK, 4 bursts of 7.3-7.7 s with the bus at 320 MHz, wsdr-studio on one 8812BU (40 MHz around the carrier), the other one recording. All sent, none late. The copies are the same on both sides of the carrier.
  - **The carrier was back**: 9 steps in Q in all four bursts, locked to our own carrier (`carrier.txt`), though the same correction had left 0.6 steps or less in the start before. SNR 25 dB at 5 MS/s, 30.5 with the carrier taken out in the evaluation (`budget4.txt`).
    So the null moves from one start to the next, as seen at 2437 MHz: a fixed correction isn't enough, it has to be measured after each start.
  - 5.12 MS/s (25 cycles a sample exactly) was no better than 5: 30.3 dB with the carrier taken out.
- **Narrow signals, with the carrier measured first** (`air5.txt`, `air5-eval.txt`, `bleed5.txt`, `bleed5.png`): owner's OK, 1 s of calibration and 3 x 6.6-6.9 s, bus at 320 MHz, one receiver. All sent, none late.
  - **Calibration** (`air.py`, set 4): a tone with 0, +-16 steps in I and +-16 in Q added, a fifth of a second each; the five powers of the carrier give what is left of it (to 0.1 step in a simulation that wasn't kept). It found -0.6 and +8.0 steps; with that taken off the carrier is 39 to 43 dB under the tone instead of 24.

  | Signal | SNR | First copy | It starts at |
  |:--|--:|--:|--:|
  | 1.6 MHz wide, sent at 2.5 MS/s | 36.8 dB | -16.6 dB | 1.7 MHz |
  | 1.6 MHz wide, sent at 7.5 MS/s | **37.2 dB** | **-30.0 dB** | 6.7 MHz |
  | 2.5 MHz wide, sent at 7.5 MS/s | 34.0 dB | -27.5 dB | 6.3 MHz |

  - So a narrow signal is best sent at 7.5 MS/s: as clean, and the copy 13 dB lower and four times as far away. 256-QAM has 3 to 4e-4 bit errors in all three.
  - A few frames were hit by something short on the channel (Wi-Fi traffic, probably): most of the bit errors are in them.
- **The PC's messages are what is left** (`messages.patch`, `holdups.txt`, `timing-messages.txt`, `timing-long-messages.txt`, `stream-messages.txt`; transmitter off). A test build reads the DC word back after each store, so it sees when the store is through: one that meets a message on the bus comes up to 5 or 6 cycles late with 8 words a message at 320 MHz,
  10 with 16 or 32; about twice as much at 160 MHz. With the older loop, itself up to 9 cycles off there, the worst was 40 with 64 words and 145 with 256.
  - **Shorter messages don't work out:** the card takes about 1.25 M messages a second, however they are queued (one doorbell for up to 32 tried). 4 words run dry at 5 MS/s after 0.1 to 1.5 s, 2 words at once, and at 320 MHz 4 words disturb only 10-20 % less. 8 stays.
  - A signal that repeats within the ring (`PLYL`) needs no messages, so it should have none of this (not tried on air).
- **`0x81026008`**, called the bus DVFS dividers in n0p/mt7921-re, holds three dividers, all at 160 MHz in both modes. Each lowered to 80 MHz changed neither the bus nor the processor nor any timing here (`levels.txt`, `meter.txt`).
