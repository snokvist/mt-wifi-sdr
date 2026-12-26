# Log

## 2026-12-17 — Imported upstream, first run on the desk PC
- Repo started from zrgravity/mt7922-sdr `ae3e810`. Added `driver/mt76-sdr-ubuntu-7.0.patch`, `MT76_PATCH`
  in `tools/build.sh`, `tools/nds32-binutils.sh`, the agent files.
- First run: gate passed, 40/80 MS/s continuous, 160 gapped, AGC finding, zero runs at packet onsets.
  FINDINGS "First run", `evidence/2026-12-17-first-run/`. Also written up in wifi-sdr PR #61.

## 2026-12-17/18 — 5 GHz, chain 1, own tables
- Readback hook (`driver/mt76-adie-read.patch`), `tools/adie_scan.sh`: 38 channels of A-die state and
  four channels of PHY state from the stock firmware. `tools/gen_tables.py` -> `driver/sdr_tables.h`;
  `sdr_rf.c` tunes two bands. 5 GHz receives the home AP and a camera on ch 140. Tap 5 = chain 1.
  Zero runs located (just before frame onsets, all taps); not fixed. debugfs `mt7921_sdr/{phy,rf}`.
  `tools/band_check.py`. Evidence `evidence/2026-12-17-5ghz/`.
- Another session ("Hard nut to crack") asked about the 8812BU on bus 8: not ours; its camera on ch 140
  is the 5700 MHz signal in these captures.

## 2026-12-18 — Bench against the 8812BU, tables A/B, chain API
- 8812BU on 1-1 (owner: "free"), wifi-sdr lock `8812bu` held 00:10-00:19, adapter put back on USB 2.
  `tools/bench_run.py`, `tools/bench_compare.py`. Side by side at 5190 and 2422 MHz; 60 s runs.
- Author's 2.4 GHz state vs ours, alternating at 2437: ours better (`evidence/2026-12-18-bench/tables_ab.py`).
- `MT7921_SDR_CHAIN` ioctl, INFO.chain, Soapy channels 0/1. Evidence `evidence/2026-12-18-bench/`.

## 2026-12-18 — Both chains at once
- From w1700k's MT7996 capture-mux notes: domain 0 (mode 0x11) runs here; SEL0 0x0e interleaves chain 0 /
  chain 1, RATE0 sets the word rate, no zero runs. `MT7921_SDR_CHAIN` 2, Soapy [0, 1]. 60 s at 40 MS/s
  each clean. Bench correction: chain 1 is near the 8812BU at 5 GHz. Evidence `evidence/2026-12-18-dual/`.

## 2026-12-18 — Gain at the dual tap, what blanks taps 4/5
- Dual tap is before the digital gain (no effect -12..+24); headroom and LNA trade-off measured.
- Bit scan of chain 0's CSD against tap 4's zero runs (~1 h): `+0x124` [27:24] = 0 stops them cleanly;
  `+0x11c` bits stop tap 4 and tap 5 but also the DC tracking; `+0x120` / `+0x13c` act as detect
  thresholds on both chains. Tap 5 not fixed cleanly. Not in the driver yet (needs the owner's OK to
  load a changed module). sdr-down: 316 rf, 289 mcu restored, 0 failed; Wi-Fi and BT back.
  Evidence `evidence/2026-12-18-gain/`.

## 2026-12-18 — Zero-run fix in the driver, 6 GHz
- Owner OK to load changed modules. `sdr_capture_ops` clears chain 0 CSD `+0x124` [27:24]: 60 s clean at
  40 and 80 MS/s, both taps, control by debugfs confirms. Evidence `evidence/2026-12-18-gain/`.
- 6 GHz: `iw reg set NL` (the AP's country; resets at reboot) so monitor mode keeps 6 GHz; A-die and PHY
  readback; `gen_tables.py` band `6g`; driver band 5925-6440 MHz; Soapy range. Tuning shown by the 40 MHz
  comb; no 6 GHz transmitter in range. Regenerated tables raise chain 1 ~5.5 dB on 2.4/5 GHz (vendor
  values for 27 registers), same SNR. sdr-down: 343 rf, 35 mcu restored, 0 failed; stock modules back,
  Wi-Fi and BT up. Evidence `evidence/2026-12-18-6ghz/`.

## 2026-12-18 — 6 GHz reception; chain 1 gain fix
- Owner OK: radiated CW from the 8-1 RTL8812BU at lowest TX power (wifi-sdr branch `tx-6ghz-test` adds
  channels 199 / 229 to the radiated guard; local allowed list reverted, build/wsdr_txprobe rebuilt from
  notes-mt7922 afterwards; 8812bu lock 07:08 to the end of the test, peers told). MT7922 receives it at
  5805, 5995, 6145 MHz on both chains.
- Found on the way: with `+0x124` cleared chain 1 ignored the GAIN ioctl (frozen gain). Fixed with the A-die
  clamp on port 0 too. The 27 extra 2.4/5 GHz registers of 9008a0a were not the cause, but are 6 GHz-only
  again, put back on leaving 6 GHz. sdr-down: 344 rf, 35 mcu restored, 0 failed; Wi-Fi and BT back.

## 2026-12-18 — gain calibration; studio backend
- Owner OK: radiated CW (8-1, lowest power), the 1-1 8812BU as receiver. MT7922 gain table (FINDINGS "Gain
  calibration"); the 8812BU side-by-side was saturated (dongles too close). Scratch TX build from branch
  tx-6ghz-test, allowed list passed as a scratch file: the lab files were not touched. Lock taken and released.
- wifi-sdr PR #64: Receiver on the MT7922 (`--pid 0x0616`); wsdr-studio PR #82 on top. Bluetooth came back
  powered off after one sdr-down (bluetoothctl power on); the next time it was fine.

## 2026-12-18 — studio merged and run
- Review of wifi-sdr #64 found that a GAIN on the running stream (and the words thrown away after a retune)
  could swap chains A and B; fixed (chain order tracked across retunes; gain changes stop and start).
  48 retunes 6105 <-> 6145 MHz kept the order. Merged #64 (dcb7c78), studio #82 (pin) and #83 (label "PCIe").
- Studio's desktop shell (dev, --no-sandbox as the AppImage on this Ubuntu) on the card: 5190 MHz, 40 MHz span,
  spectrum and waterfall live; one device gap right after start, none in the next 60 s.

## 2026-12-18 — mailbox polling
- `sdr_cmd` polled the program's mailbox every 10 ms; a command takes well under 1 ms, so every PHY write
  cost ~10 ms (GAIN ~16 of them: 293 ms; START 121 ms). It now polls every 20-50 us for the first ~150
  polls, then every 10 ms; same timeout. GAIN 8-9 ms, START 14 ms, TUNE 11 ms, STOP 5 ms; no "not done".
  Through wsdr::Receiver: gain hops leave 39 ms holes (was 324), a 2437 -> 6105 MHz retune 54 ms (was 550).
  Rechecked: 60 s at 40 MS/s both chains 0 restarts; zero runs 0 on taps 4, 5 and the dual tap; LNA 4 -> 0
  moves both chains on 2.4, 5, 6 GHz as before.

## 2026-12-18 — side-by-side with a weak carrier
- 8812BU in receive only: no visible LO leak. `wsdr_txprobe lok` with LO injection off: the residual leak at the
  IDAC null is ~60 dB below the CW, stepping 6.7 dB per 6 codes. Both receivers linear and noise-limited;
  8812BU +6.5 dB C/N0 over chain 0, +10-13 over chain 1, at a few cm from the source (geometry not separated).
  Lock taken and released; bus 8 reset; lab files untouched.

## 2026-12-18 — TX: tone generator
- Others: mt7921-re (tone generator, DC word as a slow DAC, no IQ playback, "collapse" at 0.35 s), nullcon 2026
  MtkWifiRev (raw I/Q TX is future work). Fable review blocked by safeguards; owner said go ahead without it.
- SDR mode, mt7921-re's TxTone writes through debugfs phy: a carrier at 5805 MHz (9 bursts of 4 s, chain 0,
  power 0, all registers restored). The level holds; the synthesizer drifts down 1.4-1.75 MHz in 4 s; reloading
  the word doesn't help; DC 0 = DC 64 (LO leak). A-die synth block matches the stock RX capture.
- Lock taken and released, peers notified; sdr-down: 315 rf, 39 mcu restored; wlp2s0 and hci0 back.

## 2026-12-18 — TX: vendor single tone, and a leak the restore leaves on
- MediaTek rftest.h IDs (SINGLE_TONE 15, matching mt7921-re). `driver/mt76-test-ctrl.patch`: allowlisted
  TEST_CTRL in debugfs. Stock mode, monitor at 5805: the vendor tone sets our PHY sequence but radiates nothing
  at power 0.
- The "RX LO leak" was a carrier our restore leaves on after a tone; it ran ~10 min in the first session until
  sdr-down. Confirmed with a 1 s burst + 15 s watch; sdr-down ends it. CLAUDE.md now says sdr-down after bursts.
- /tmp (14 GB tmpfs) filled with a 3 GB recording; cleared my scratch. Lock taken/released, peers notified;
  wlp2s0 and hci0 back, stock mt7921e loaded.

## 2026-12-18 — TX: the stop, no drift, the DAC null, the vendor tone
- The leftover carrier: no register write-back ends it (A-die and 20 PHY pages); RST_CTRL 0x83080014 = 0x38048
  then 0 does. mt_tone.py pulses it now; 11 bursts since, all quiet after.
- With a clean stop the carrier is stable (5 kHz, 0.6 dB over 6 s, three bursts back to back): the 1.5 MHz drift
  was the leftover TX state.
- DC word = I/Q DAC with a (+1024, 0) offset; DC (-1024, 0) nulls the carrier by ~47 dB.
- Vendor single tone radiates only after CHNL_FREQ = 5805000; then it matches ours. Power 0..0x10 without it: nothing.
- Lock taken/released, peers notified; stock driver, wlp2s0 and hci0 back.

## 2026-12-18 — TX: on-chip DAC (program command 3)
- `dac` in sdr_fw.S: NCO from a 256-entry Q15 table into the tone's DC word, paced (1/256 us) or free-running, ends on
  count / host stop / its own 8 s cap, then TX off by itself (RST_CTRL pulse). debugfs `dac`; `mt_tone.py --dac`.
- 250 kS/s and 1 MS/s paced exactly; 2.91 MS/s free-running; paced max 1.61 MS/s. SSB line, image -31..-34 dB,
  carrier -33..-44 dB, ZOH copies as sinc predicts. sdr_check PASS on the new program.
- Lock taken/released, peers notified; wlp2s0 and hci0 back. Previous modules kept in ~/.cache/mt-tx/ko-before-dac.

## 2026-12-18 — TX: host-fed samples (program command 4), I/Q correction
- SYSRAM ring at 0x403c00 (4096 words), found unused and checked; debugfs `play` feeds it over BAR0.
- 1 MS/s for up to 7 s without underrun, 1.5 MS/s at 6 MB/s; FM at the J0 null matches Bessel theory.
- Opus review (read-only) fixes applied: loop order, period cap, stop on timeout, late resyncs. I/Q pre-correction:
  image -33 -> -54 dBc, carrier -48 dBc. Lock taken/released, peers notified; wlp2s0 and hci0 back.

## 2026-12-18 — TX follow-ups: spurs, the carrier, pacing
- Two Opus reviewers (measurement, firmware timing). fine_psd.py: stitched, aligned 65536-pt FFTs.
- The ±rate/64 spurs were analysis leakage plus bus 8's own skirt humps: identical on a plain carrier; flat with
  tone frequency. The carrier is a real leak with two paths (different Q nulls at the two receivers), not from
  chain 1 (--chain0-only identical). Cycle-counter probe prepared by a reviewer, not run (owner first).

## 2026-12-18 — TX: cycle-counter pacing
- Probe approved by the owner: the core reports a performance monitor; $PFMC0 counts 128 MHz cycles. No trap.
- PLAY paced on it ('PLYC'), housekeeping spread over 4 samples: clean to 2 MS/s on air; the TIMER clock's uneven
  steps at 1.5 MS/s gave -28 dBc lines, gone with the cycle clock. The ±1.83 kHz lines are bus 8's receiver.

## 2026-12-18 — TX: bus limits, interpolation, the PDA path (no RF)
- BENCH: DC store 21.6 cycles; loads from data RAM overlap, SYSRAM loads and other stores don't. 10 MS/s is out.
- Interpolating PLAY runs 4.5 MS/s (tone off). Opus research: no TX playback engine anywhere public.
- The PDA writes host data into data RAM (verified). Re-arming it while busy crashed the ROM (WF bus death):
  stock driver and Bluetooth need a cold boot. pda now waits for done. Owner told.

## 2026-12-18 — TX: 5 MS/s arbitrary I/Q with the tone off; card down again
- PDA completion test corrected; 11000 re-arms clean. DPLAY: 5 MS/s, every word checked, 0.1 % late.
- First RF attempt sent no samples: a receive stream leaves the PDA's DMA direction off. Unloading with messages pending
  wedged the PCIe DMA; bus reset and a joint WFDMA/WFSYS reset didn't help: cold boot needed. Fixes built, not run.

## 2026-12-18 — TX: 5 MS/s arbitrary I/Q on air
- The DMA-enable fix works after a receive stream. 256-byte download messages disturbed the output; 128-byte ones don't.
- QPSK streamed at 5 MS/s: 12.3 % EVM; repeated from data RAM: 5.2 %. Errors only at 4096-sample block boundaries.
- Boundary work spread over 8 samples: no symbol errors at 4 and 5 MS/s. Short last transfers are padded to 128 bytes.

## 2026-12-18 — TX: what moves the EVM
- Mains-locked (50 Hz) broadband noise switches the 8812BUs' gain; it is there without the MT7922. Not a transmitter fault.
- With the level tracked: 4.4-5.6 % from data RAM, 8.4-9.1 % streamed at 5 MS/s. The transfers are the next thing to improve.

## 2026-12-18 — TX: 32-byte messages, FM video, a hang
- Own descriptors: 32-byte messages at 5 MS/s, EVM 6.3-6.7 % (was 8.3-9.1 %). Streamed B/W FM video decodes.
- Correction: the zero symbol errors were one run; it is 12-33 of ~204000, at block starts.
- A DPLAY without SYSRAM loads hung the card (a mailbox word used twice): cold boot needed. Fixed, emulated on the PC, not run.

## 2026-12-18 — TX: block-start errors gone, silent bursts understood in part
- Lap tags instead of a SYSRAM load: 0-1 wrong symbols per burst at 5 MS/s.
- The PHY switches TX off by itself now and then. Cure found (`0x830ad4d0/d8` toggled), built into DPLAY; trigger unknown.
- 7 s FM videos decode; the feeder ran dry once at 5 MS/s.

## 2026-12-18 — TX: the sample feeder, and a hang in a receive stream
- The driver reports the feeder's margin and stalls (`dplay_stat`). 18 runs of 7 s: never under 3.3 ms of samples, longest stall 0.83 ms (preempted).
- A short receive stream before a playback killed the WF bus (cause unknown, cold boot). The TX tools no longer make one.
- The feeder now runs at real-time priority. Both changes not run yet.

## 2026-12-18 — TX: the feeder's dry runs explained, goggles lock
- The feeder ran dry when it shared a CPU with the USB 3 receiver's interrupts (2 of 8 against 0 of 8 on a quiet CPU). It now picks a quiet one.
- HDZero goggles hold the picture with -40 or -15 IRE on the carrier, not with 30 IRE.

## 2026-12-18 — TX: wider spans and other syncs on the goggles
- 2.4 and 2.7 MHz spans lose the picture at times and add no contrast; a deeper sync or plain 262-line fields don't stop the sideways jumps. Video 10's setup stays.
- mt_tone.py's CPU choice ran on air (8 of 8 clean); its full restart brought TX back once.

## 2026-12-18 — TX: our own link benchmark
- `bench.py` replaces judging by eye: 4 MS/s 28 dB, 5 MS/s 24.7 dB, 5.3 MS/s 23.8 dB; re-arming every 13 ms costs 1 % of the samples and is needed.

## 2026-12-18 — TX: review and cleanup
- An independent review found the streaming path sound, two ways to hang the card through debugfs, and half the program superseded. Those experiments are removed and the bugs fixed (results.txt 90); all tests pass on the card and the link is as good as before.

## 2026-12-18 — TX: one burst as a driver call
- `MT7921_SDR_TX` replaces the root-only script: limits enforced, transmitter always switched off again, same link quality.
- The PHY's own TX drops caught in mid burst: each gap ends at the next re-arm. Trigger still unknown.

## 2026-12-18 — TX: the dropouts came from the card's own receiver
- The reset after every burst wakes the MAC receiver for ~0.1 s, and it takes the radio from a burst started then: 10 bad starts in 20 provoked bursts, 0 in 20 with the receiver off. The driver now switches it off for each burst: 40 provoked 1 s bursts without a dropout.

## 2026-12-19 — TX: the 13 ms re-arming was the main damage; correctness review
- With the receiver off, 36 provoked bursts (60 s on air) had no dropout without re-arming. It now runs every 1/8 s instead of every 13 ms: frames with QPSK errors from 5 % to under 1 %.
- An independent review found ten faults; the two that could leave the transmitter on (slow samples before the start, a tone left over from a killed program) are fixed, and the others in the driver and scripts too (results.txt 107).

## 2026-12-19 — TX power step, clean receiving after a burst, failed tunes
- The power field moves 0.12 dB per step (0 to 8 tested); the driver stays at 0, the lowest of those.
- START waits until 0.3 s after a burst, because the card's receiver stays awake for up to 0.24 s: 40 of 40 clean. Leaving that receiver off for good stops or freezes the samples.
- After a tune that failed during a band change, the next one sets the whole band up again.

## 2026-12-19 — breaks marked for the reader, TX power field up to 80
- `read()` never crosses a break any more, and the new `MT7921_SDR_BREAKS` numbers the pieces: 8879 breaks for 8879 device gaps at 160 MS/s, samples
  coherent across every other block border. Also after host drops and restarts. INFO and 40 / 80 MS/s readers are unchanged.
- A review found two old, unlikely faults, fixed: an event arriving late during a restart could put old samples into the new stream, and a `read()` or ioctl
  on a file still open after the card is gone could hang or touch it. 26 restarts under a waiting `read()`: every one a new number, no early end.
- 5 MS/s data at 1/4 of full scale is as clean at power 80 as at 0.
- The TX power field is even at 0.12 dB per step up to 80 (+9.5 dB). The driver still sends at 0.

## 2026-12-19 — transmit gain
- `MT7921_SDR_TX_GAIN`: 0 (the lowest power, and what every open starts with) to 80, 9.5 dB in all; higher values are refused. `tools/sdr_tx.py` takes it as
  a fourth argument; wifi-sdr and SoapySDR get it as a TX gain in dB. Six bursts: levels within 0.6 dB of what was asked, quality unchanged.

## 2026-12-19 — the noise hump at 160 MS/s was a 20 MHz analog filter
- START now tunes before it sets the rate: a band's table resets the analog filter to 20 MHz, so the first stream in another band had the wrong width at
  40, 80 and 160 MS/s. Found through the studio session's hump of 6-7 dB at 6185 MHz. The eleven words copied from a 5250 MHz state had nothing to do with it.
- The eleven words are gone from the driver: they keep no write in SDR mode.
- New open point: in 3 of 13 sessions one chain was 10 or 16 dB too high from sdr-up to sdr-down (FINDINGS).

## 2026-12-19 — the 10 / 16 dB level fault: found, not fixed
- In some sessions a chain keeps its old digital gain although the register reads the new one. Three fixes tried on the card; the one that set the gain
  nearly every time brings zero runs into normal use, so the driver stays as it was. FINDINGS has the mechanism, who sees it and how to check.

## 2026-12-19 — the dip at the centre
- Its width follows the AGC's LNA step at the moment the gain updates are shut; retuning doesn't matter. Bring-up now shuts them on a quiet 6 GHz channel and
  checks: narrow on chain 0 in every start, wide on chain 1. The level fault stays (FINDINGS).

## 2026-12-19 — the 10 / 16 dB level fault: solved
- A changed digital gain is taken over only if certain of its bits change, others per chain. A GAIN now goes by way of a value with other bits; back to AGC, which had the
  fault too, also in another order. Three faulty sessions: 0 of 2340 manual settings and 0 of 1836 returns missed, the old way 82 and 87 of 540, and 222 and 0 of 450
  (chain 0, 1). No new zero runs, dip and analog level unchanged, 1.2 ms longer.
- The narrow dip isn't certain: 1 of 73 starts stayed on LNA step 3 (FINDINGS).

## 2026-12-19 — a transmit stream without an end
- `TX_START`, `write()`, `TX_STOP`: I/Q as long as wanted, silence when nothing is written. Built, checked in the emulator and on the card with the transmitter off.
  First on-air test: stopped after 0.09 s of its opening single burst, its sender ran on a USB receiver's CPU. Second: 60 s without a break, 1546 of 1546 packet frames
  received, but a weak carrier stayed on after the card ended a stream by itself. The program now takes every register back; `sdr_tx.py` picks quiet CPUs.
  Third (18 s, only the ways a stream ends): quiet before `TX_STOP` after all four streams the card ended by itself.
  Then the re-arming every 1/8 s went: the driver looks every 10 ms whether the transmitter is on. Fourth on-air test (82 s, with and without it): no dips and no dropout without it.

## 2026-12-19 — transmit stream: a short delay
- `MT7921_SDR_TX_AHEAD`: a limit for the samples waiting; the card's ring is filled less at low rates. With nothing on air 7.1 ms at most instead of 56.7 at 5 MS/s, with a real-time writer.
- Found while testing it: with every core busy a stream broke off after some seconds, on main too. The messages to the card follow each other faster now (150 % of the play rate instead of 125);
  fifth on-air test (55 s): the signal is as good as before.

## 2026-12-20 — a transmit filter
- The wsdr-studio session found the 17-tap filter TX passes; the driver sets two of its values at bring-up. The copies of the signal 9 to 20 MHz from the channel fall by 9 to 39 dB, the nearest ones hardly.
- Transmitting also at 5745, 5765, 5785 and 5825 MHz. One on-air test for both (12 s): the new channels are as good as 5805.
- Transmitting also at 2422, 2437 and 2452 MHz, with a carrier null and an I/Q correction of its own for 2.4 GHz, found in one 8 s on-air test and checked in a second one.
- A second TX filter exists, but only one of I and Q passes through it: no use against the copies.

## 2026-12-20 — MT7921
- Card tables read with the vendor firmware on the owner's second PC (`tools/adie_scan.sh`), then the port: program, tables, LO with VCO
  calibration and 80 MHz filter per chip. First start worked: 40 and 80 MS/s on both chains and bands. Both chains at once ran twice as
  fast as asked; fixed, 60 s on each band clean. Gain steps from beacons. MT7922 rechecked with the merged driver. FINDINGS "MT7921", `evidence/2026-12-20-mt7921/`.

## 2026-12-20: one SoapySDR module

- Removed `soapy/` (`driver=mt7922`, upstream's, MIT, last at `03c93c0`). wifi-sdr's module (`driver=wsdr,pid=0x0616`, GPL-2.0) is the one kept: it also reaches 6 GHz, transmits,
  knows the MT7921, has gain in measured dB and reports an overflow when the program reads too slowly; the old one had none of that.
- Only the old one had: chain 1 alone at 80 MS/s, both chains at 80 MS/s each (gapped), 160 MS/s (gapped, without telling where), tuning to any frequency in hardware (wifi-sdr's: 5 MHz steps,
  the rest shifted digitally), and LNA, LPF and digital gain as separate settings. The driver still has all of them (`MT7921_SDR_START`, `_CHAIN`, `_TUNE`, `_GAIN`). What is worth adding to wifi-sdr: ROADMAP D.

## 2026-12-20: 5 MHz frames at the faster rates

- The card's own 5 MHz frames at 9, 12 and 13.5 Mb/s on air, 60 each, once: 151 of 180 right, the other 29 wrong only in the checksum's last one or two bits. FINDINGS "The card's own 5 MHz Wi-Fi frames", ROADMAP A.1.
- The UDP link at these rates, once, 47 s: 32,027 of 32,109 packets, every byte right, up to 4.90 Mb/s of data. The receiver accepts a checksum wrong in the last two bits only; for that devourer's `rxdemo` has to pass damaged frames on (`DEVOURER_RX_KEEP_CORRUPTED`).
- Both directions at 5 MHz, once, 39 s: one 8812BU at the far end sends and receives (devourer's `duplex`), a second one next to the MT7922 receives. There 0.3 % lost, back up to 14.8 % while the MT7922 sends, nothing lost with only one side sending; round trip 2.2 ms. ROADMAP A.2.
- Answers sent once, twice and three times (7 ms apart) while the MT7922 sends at 80 % load, once, 36 s: 14.6, 2.75 and 0.75 % lost; there 0.4, 0.7 and 1.3 %.
- Repeats of lost packets over a simulated link: RIST and SRT compared (`arq.py`), RIST is the first choice for the real link: as good with a 100 ms buffer, always starts at once, fewer packets back. ROADMAP A.2.
- RIST over the real 5 MHz link, both ways, once on air (`two.py` with `RIST`): 8550 of 8550 packets at 3 Mb/s; no frame was lost in the first half, 5 % thrown away in the second; delay 104 ms. Once more with RIST's encryption, which hides the PC's name and hardware address: the same for packets and delay. ROADMAP A.2.
- Telemetry over the 5 MHz link, once on air (`two.py` with `TELEM=1`): small plain UDP packets both ways at 1.5 Mb/s, 3 of 3000 lost, delay about 1.4 ms. ROADMAP A.2.

## 2026-12-20: 5 GHz up to 5945 MHz

- The limit at 5850 MHz raised: MT7922 5150-6440 without a gap, MT7921 to 5945. Found and fixed on the way: no lock on the MT7922 at some centres in 5810-5850 MHz. Received on both cards (own lines, analog video at
  5806 MHz), 6 + 6 s sent at 5825 MHz; nothing received yet that was sent above 5850. FINDINGS "The top of 5 GHz".

## 2026-12-25: DMA and the bus clock

- Owner's OK for the tests, and for overclocking the bus to 192, 240 and 320 MHz. Thirty-nine SDR sessions, 12 with `faf3024` plus an experiment patch, the others with main plus `stream.patch` or `loop.patch`, every one ended with 0 failed undo entries and Wi-Fi back;
  8812bu lock taken and released. After one of them Bluetooth was powered off (`bluetoothctl power on`).
- DMA writes the PHY only about 10 % faster than the processor. Found the bus divider and a frequency meter; the bus ran at up to 320 MHz without a fault: 8.4 M PHY stores/s.
  With an unrolled loop a dry stream of 7.5 MS/s held for 15 s; the PC feeds it with little to spare.
- On air, owner's OK, 4 x 2 s at 5805 MHz, lowest power, both 8812BUs receiving: 5 MS/s is 2.7 dB cleaner with the bus at 320 MHz; 6.5 and 7.5 MS/s are worse than 5, spoiled at the start of every block. The copies beside the band measured.
- New play loop (patch): waits to the cycle, block work spread. 7.5 MS/s without a late sample, jitter 0.29 cycles. On air again, 6 x 2 s, with an analogue video transmitter on the channel: block starts and carrier leak gone; 3.1 MHz at 7.5 MS/s has its first copy 6.7 dB lower.
- The same on a quiet channel: 34 dB SNR at 5 MS/s with the bus at 320 MHz (27 at 160), 29 at 7.5 MS/s. Messages shorter than 8 words are more than the card can take. Four longer bursts to look at in wsdr-studio: the carrier null had moved by 9 steps since the start before. With a calibration first, 1.6 MHz at 7.5 MS/s: 37 dB SNR, first copy at -30 dB. FINDINGS "Past 6 MS/s".

## 2026-12-25: The play loop into the driver

- `firmware/sdr_fw.S`: the loop of `evidence/2026-12-25-bus-clock/loop.patch`, same image. Driver: `sdr_tx_fast` (off by default) raises the bus clock to 320 MHz while transmitting and allows 7.53 MS/s. `fw_emu.py`: jumps, timing, long plays that fall behind.
- Checked with the transmitter off in both modes (`evidence/2026-12-25-play-loop/`), nothing sent; seven SDR sessions, each ended with 0 failed undo entries and Wi-Fi back. Found and fixed on the way: a stream at 7.5 MS/s cut off on a busy PC; the bus left at 320 MHz after a stream that
  ended by itself; emulator cases that didn't check the timing. FINDINGS "The play loop in the driver".

## 2026-12-25: A feeder that sleeps

- `sdr_pda_feed()`: 60 messages a doorbell, a timer between the groups. 14 to 19 % of a CPU instead of 78 to 90, and no cut with a busy loop on every CPU. The 16-word messages of the change before are out again. Transmitter off throughout. FINDINGS "The feeder sleeps".

## 2026-12-25: The highest rate for every signal, the carrier, levels

- `sdr_tx.py`: converts to 5.5 or 7.5 MS/s, `--db`, `--packets`, `--as-is`, always as a stream. New: `MT7921_SDR_TX_NULL`, `tools/tx_null.py`. A review found and we fixed: files without the 8 s limit, a channel check that short traffic or a dead receiver passed, a correction left set after Ctrl-C.
- Transmitter off throughout, the session for on air (`evidence/2026-12-25-tx-tool/air.py`) rehearsed with both 8812BUs. FINDINGS "Sending at the highest rate".
- On air at 19:34, once, 22 s, with the owner's OK: 11 of 11 bursts, quiet after each, 0 failed undo entries. Conversion, levels and the carrier work; the sleeping feeder costs 3 dB at 7.5 MS/s, so nothing merged.
- The 3 dB: a few samples up to 19 cycles late, because the card moves several queued messages in a row. Each message is two buffers now. On air at 20:22, once, 9 s, with the owner's OK: 29.0 / 28.9 dB against 29.3 / 29.2 with the old feeder.

## 2026-12-25: More margin for the feeder; carrier over time; +3 and +6 dB

- The driver follows the card by the clock between its reports: the feeder may be held up for 2.2 instead of 1.7 ms at 7.5 MS/s. Transmitter off. A review found that the estimate could run ahead with an adjusted clock; fixed before it was used on air.
- On air at 20:43, once, with the owner's OK: the carrier was steady over 2 minutes but differs between two receivers; +3 and +6 dB with full samples showed no distortion at the further receiver; +9.5 not sent, the closer receiver was at its limit.

## 2026-12-25: Receiving on another channel while the card sends

- On air at 21:35, once, with the owner's OK, 11 s: sending at 5805 MHz leaves an RTL8812BU beside it undisturbed at 2437 MHz and raises its noise by up to 5 dB on 5 GHz. FINDINGS.

## 2026-12-25/26: The MT7921 transmits; a two-way link

- Transmitter off first: ring, bus clock, refills, 75 s streams. Then on air with the owner's OK, 5745 MHz, runs of up to 30 s, the channels listened to before each: first tones at 23:13, the first two-way link at 23:57 (90 % of the MT7921's packets), without a loss at 01:09.
- Four faults on the way, all in how it was used: a rate rounded by 66 ppm, rates that aren't 24 cycles, a carrier correction that hurt further away, and the crystals' offset taken out in the samples instead of the LO. FINDINGS "The MT7921 transmits".
- A poor start of the MT7921's transmitter lasted until the next one; about 3 of 10 in most sessions. Several causes suspected and taken back (leftover carrier, bus divider, GO); then found: the cycle, modulo 8, at which the TX path is armed. The program now does it at the samples' own cycle: 0 of 142 starts poor. FINDINGS.
- Later that day: rates below 3.2 MS/s had the arm word at the wrong place (17 dB more noise at 2.67 MS/s), the link's first seconds lost packets to a carrier on the data; both fixed. The MT7922's gain index found by reading; writing it has no effect, the words are read-outs. FINDINGS.
- Three minutes at 01:20: poor for the first. A review (no fault that leaves the transmitter on): `sdr_tx.py` asked for the MT7922's rates on an MT7921, `follow.py` ignored a restarted other end, texts; fixed.
- The driver: `sdr_tx_mt7921`, `sdr_tx_mt7921_power`, `sdr_chip` with ring, refill, bus clock and rates; transmitting up to 100 kHz beside the listed channels. Every session ended with 0 failed undo entries and Wi-Fi back.
