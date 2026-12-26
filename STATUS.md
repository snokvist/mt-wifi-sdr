# Status

_Updated 2026-12-26_

## Works

2.4 GHz (2390-2500 MHz), 5 and 6 GHz (5150-6440 MHz) on this die's own tables (5826-5954 MHz: no vendor values, FINDINGS "The top of 5 GHz"); 6 GHz
receives (a radiated CW from an RTL8812BU at 5995 and 6145 MHz on both chains). **Almost no zero runs** (one in 7 s in 4 of 28 starts) on any tap: bring-up clears chain 0 CSD
`+0x124` [27:24] (FINDINGS "What blanks taps 4/5"). One chain (0 or 1, tap 4/5): 40 and 80 MS/s
continuous, 160 gapped (pieces of 83968 samples, 58 % kept; `MT7921_SDR_BREAKS` tells them apart). **Both chains at once** (`MT7921_SDR_CHAIN` 2): 40 MS/s
each continuous (320 MB/s), 80 each gapped, taken before the digital gain. 60 s runs clean (40 MS/s on
2.4 GHz, 40 and 80 on 5 and 6 GHz). Live retune within a band, manual gain, on Ubuntu 7.0.0-48 (FINDINGS). debugfs
`mt7921_sdr/phy` and `rf` in SDR mode, every write undone at `sdr-down.sh`. Against an RTL8812BU on the
same air: chain 1 is close at 5 GHz (28 against 30.6 dB beacon SNR), chain 0 ahead at 2.4 GHz.

**MT7921** (`14c3:7961`, 2026-12-20, one card): 40 and 80 MS/s on either chain, 40 each on both at once, 2.4 and 5 GHz (to 5945 MHz); gain
steps measured. **It transmits as well** (2026-12-26, off by default, up to 5.85 MS/s), and a two-way link with an MT7922 loses nothing at 3 to 6 ms of delay: FINDINGS "The MT7921 transmits". wifi-sdr and its SoapySDR module take it too (wifi-sdr #83). FINDINGS "MT7921".

## Next

0. **Studio works on the card** (merged 2026-12-18: wifi-sdr #64, wsdr-studio #82 and #83; `--pid 0x0616`).
   A gain change costs ~40 ms of samples, a band switch ~55 ms (`sdr_cmd` polls finely now: GAIN 293 -> 9 ms,
   START 121 -> 14 ms).
   Once per open the card may overrun right after the first START (one device gap, one restart).
1. **Side-by-side:** a weak carrier without attenuators works (`wsdr_txprobe lok`, LO injection off; FINDINGS
   "Side-by-side with a weak carrier"): both linear, both noise-limited; the ranking needs equal geometry
   (a USB extension). Or **a cabled bench** against the 8812BU, per chain and per band (needs coax and attenuators): the radiated
   CW mixes antennas and geometry.
2. **Measuring TX:** `evidence/2026-12-18-tx/bench.py` (SNR, bit errors per modulation, lost frames from one burst; 24.7 dB at 5 MS/s,
   28 dB at 4 MS/s, repeats within 0.1-0.8 dB). Analog video for goggles is done as a proof of concept (owner).
   **TX** (FINDINGS "TX: the tone generator"): a CW at 5805 MHz from SDR mode, stopped cleanly by an `RST_CTRL`
   pulse, stable within 5 kHz / 0.6 dB over 6 s; the tone's DC word is a working I/Q DAC once its (+1024, 0) offset
   is cancelled (-47 dB). The vendor's own single tone (stock mode, `driver/mt76-test-ctrl.patch`) matches it once the
   test-mode channel is set. **On-chip DAC** (program command 3, debugfs `dac`): 1 MS/s paced and 2.9 MS/s
   free-running SSB tones; **host-fed samples** (command 4, debugfs `play`, ring in SYSRAM `0x403c00`): 1 MS/s for 7 s
   without underrun, FM matching Bessel theory; with I/Q pre-correction image -54 dBc, carrier -48 dBc (a leak with
   two paths: the best null depends on the receiver's position). No playback spur above the receivers' skirt.
   The core's 128 MHz cycle counter ($PFMC0, found by command 5 PROBE) paces PLAY cleanly at any rate up to
   2 MS/s (`--play-clock cycles`). DC-word stores cap at ~5.9 MS/s (BENCH); interpolation runs the DAC at 4.5 MS/s.
   DPLAY (data RAM ring fed by the download agent) streams arbitrary I/Q at 5 MS/s on air (QPSK: 0-1 of ~204000 symbols wrong, EVM 5-6 %) and B/W FM video, 7 s at a time.
   **`MT7921_SDR_TX`** sends one burst of int16 I/Q safely (`burst()` in `tools/sdr_tx.py`; off unless `SDR_TX=1 tools/sdr-up.sh`): killed or not, the
   carrier goes off. DPLAY is the only TX command left; the DAC, PLAY and BENCH experiments above are at `faf3024` (results.txt 90).
   **Transmit stream** (`MT7921_SDR_TX_START`, `write()`, `TX_STOP`; `... | tools/sdr_tx.py - RATE SECONDS`): as long as wanted, with silence whenever nothing is
   written: continuous signals and packets with gaps. On air: 60 s without a break, all packets received, and quiet after every way it can end (FINDINGS "Transmit stream").
   `MT7921_SDR_TX_AHEAD` keeps the delay short: 7 ms at 5 MS/s, 10 at 2.5 and 22 at 1 for a writer that always has more, instead of 57, 112 and 278 (not on air).
   Once wifi-sdr uses it, the single burst and debugfs `play` can go.
   The EVM swings were mains-locked noise at the receivers. TX dropouts: the card's own receiver woke up; it is now off during a burst, and the driver looks every 10 ms whether TX is still on. Receiving starts 0.3 s after a burst at the earliest. Transmit power: 0.12 dB a step, tested from 0 to 80 with tones and data at 1/4 of full scale: `MT7921_SDR_TX_GAIN`, 0 at every open. Open: a receive stream that killed the WF bus once; 10 MS/s is not reachable with MCU stores or the PDA.
   **New play loop** (2026-12-25; FINDINGS "The play loop in the driver"): samples leave on their cycle, but for the first 23 of each 4096, 27 instead of 24.7 dB SNR at 5 MS/s. `SDR_TX_FAST=1` overclocks the chip's bus while transmitting: 34 dB at 5 MS/s, and up to
   7.53 MS/s (29 dB). Off by default. The feeder sleeps between groups of messages: about a fifth of a CPU instead of 80 to 90 %, no cuts on a loaded PC (FINDINGS "The feeder sleeps"), and on air within 0.4 dB of the old one, which debugfs `dplay_batch` 0 brings back. `sdr_tx.py` brings every signal to the highest rate and has a level in dB, `tx_null.py` takes the carrier off after
   each start (FINDINGS "Sending at the highest rate"). On air: conversion, level and carrier work. Up to +6 dB with full samples no sign of distortion (one receiver, 1 s each), 38.4 dB SNR at best. The feeder may be held up for 2.2 ms at 7.5 MS/s. Next: the part of the carrier that a calibration doesn't reach everywhere (ROADMAP B.4), 320 MHz for longer (B.5).
3. 6 GHz above 6440 MHz: NL allows 5945-6425 only, so no vendor state was read there.

Done: 8812BU benchmark, 2.4 GHz tables A/B (ours win), chain selection, 60 s runs, both chains at once,
digital gain and headroom at the dual tap (LNA 3 at 2.4 GHz near strong neighbours, LNA 4 at 5 GHz),
the zero runs (chain 0 CSD `+0x124`; chain 1's gain then through its own A-die clamp), 6 GHz tables and
reception.

## Gaps against wifi-sdr's USB adapters

No rates below 40 MS/s (nothing decimates yet). Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), and an internal card that needs
its own kernel module and takes the host's Wi-Fi and Bluetooth.
