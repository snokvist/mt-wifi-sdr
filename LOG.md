# Log

## 2026-12-17 — Imported upstream, first run on the desk PC
- Repo started from zrgravity/mt7922-sdr `ae3e810`. Added `driver/mt76-sdr-ubuntu-7.0.patch`, `MT76_PATCH`
  in `tools/build.sh`, `tools/nds32-binutils.sh`, the agent files.
- First run: gate passed, 40/80 MS/s continuous, 160 gapped, AGC finding, zero runs at packet onsets.
  FINDINGS "First run", `evidence/2026-12-17-first-run/`. Also written up in wifi-sdr PR #61.
