# Sample gaps in long receive streams (2026-12-18)
- The card's program sometimes pauses for 0.7-1.6 ms (normally 2 us a turn), ICAP laps the DMA and the stream's epoch restarts: one
  "device gap". Seen at 40 MS/s on both chains, the only setting run this long.
- Not from retuning: `tune_gap.py` alternates blocks with a TUNE every 40 ms and blocks without. run-1 (12 s blocks, where `same` stood
  for half the TUNE blocks) and run-2 (30 s blocks) together: 2 gaps in 384 s alone, 7 in 468 s with TUNEs; too few to call different.
- Open: what the program waits for during the pause.
