# Sample gaps in long receive streams (2026-12-18): found and fixed
The card's program sometimes stood still for 0.2-2.6 ms (normally 2 us a turn), ICAP lapped the DMA and samples were lost ("device
gaps"). Cause: the host's receive threads (`napi/phy*`) ran at normal priority and came late when the PC was busy. That a full event
ring then blocks the card's bus is the likely link, not measured. Fix: `sdr_service_setup` gives them real-time priority.

Streams of 10 s, 40 MS/s, both chains, in turn within each run; "long" = streams with a pause over 50 us:

| run | condition | streams | long | device gaps |
|---|---|---|---|---|
| A | PC idle | 18 | 2 | 2 |
| A | 8 compilers | 18 | 16 | 82 |
| A | 8 compilers, card interrupts off | 18 | 17 | 78 |
| A | direct reads of a big file (in /tmp, which is in memory here, so not the SSD) | 18 | 2 | 2 |
| B | 8 compilers, receive threads normal | 12 | 12 | 52 |
| B | 8 compilers, receive threads real-time (set by hand) | 12 | 0 | 0 |
| C | fixed driver: idle / 8 compilers / file reads | 11 / 11 / 11 | 0 / 0 / 0 | 0 / 0 / 0 |

- Not from retuning (`tune_gap.py`, run-1, run-2: 2 gaps in 384 s alone, 7 in 468 s with a TUNE every 40 ms, before the fix).
- Not from the card's interrupts: run A, and 2 x 600 s on a quiet PC with them on and off without any pause.
- wifi-sdr under 8 compilers with the fixed driver: 15 s each at 40 and 80 MS/s and in a 150 ms grid sweep, 0 restarts.
- `load_test.py` is run C's script.
