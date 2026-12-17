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
