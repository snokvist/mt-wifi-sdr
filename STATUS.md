# Status

_Updated 2026-12-18_

## Works

2.4 GHz (2390-2500 MHz), 5 GHz (5150-5850 MHz) and 6 GHz (5925-6440 MHz) on this die's own tables; 6 GHz
receives (a radiated CW from an RTL8812BU at 5995 and 6145 MHz on both chains). **No zero runs** on any tap: bring-up clears chain 0 CSD
`+0x124` [27:24] (FINDINGS "What blanks taps 4/5"). One chain (0 or 1, tap 4/5): 40 and 80 MS/s
continuous, 160 gapped. **Both chains at once** (`MT7921_SDR_CHAIN` 2, Soapy channels [0, 1]): 40 MS/s
each continuous (320 MB/s), 80 each gapped, taken before the digital gain. 60 s runs clean (40 MS/s on
2.4 GHz, 40 and 80 on 5 and 6 GHz). Live retune within a band, manual gain, on Ubuntu 7.0.0-48 (FINDINGS). debugfs
`mt7921_sdr/phy` and `rf` in SDR mode, every write undone at `sdr-down.sh`. Against an RTL8812BU on the
same air: chain 1 is close at 5 GHz (28 against 30.6 dB beacon SNR), chain 0 ahead at 2.4 GHz.

## Next

0. **Studio works on the card** (merged 2026-12-18: wifi-sdr #64, wsdr-studio #82 and #83; `--pid 0x0616`).
   A gain change costs ~40 ms of samples, a band switch ~55 ms (`sdr_cmd` polls finely now: GAIN 293 -> 9 ms,
   START 121 -> 14 ms).
   Once per open the card may overrun right after the first START (one device gap, one restart).
1. **Side-by-side:** a weak carrier without attenuators works (`wsdr_txprobe lok`, LO injection off; FINDINGS
   "Side-by-side with a weak carrier"): both linear, both noise-limited; the ranking needs equal geometry
   (a USB extension). Or **a cabled bench** against the 8812BU, per chain and per band (needs coax and attenuators): the radiated
   CW mixes antennas and geometry.
2. **TX** (FINDINGS "TX: the tone generator"): the vendor's tone sequence radiates a carrier at 5805 MHz from
   SDR mode, but the synthesizer drifts 1.4-1.75 MHz in 4 s, the carrier is mostly TX LO leak, and the register
   restore leaves a weak carrier on until `sdr-down` (find what holds TX on first). The vendor's own single
   tone (stock mode, `driver/mt76-test-ctrl.patch`) sets the same PHY state but radiates nothing at power 0.
3. 6 GHz above 6440 MHz: NL allows 5945-6425 only, so no vendor state was read there.

Done: 8812BU benchmark, 2.4 GHz tables A/B (ours win), chain selection, 60 s runs, both chains at once,
digital gain and headroom at the dual tap (LNA 3 at 2.4 GHz near strong neighbours, LNA 4 at 5 GHz),
the zero runs (chain 0 CSD `+0x124`; chain 1's gain then through its own A-die clamp), 6 GHz tables and
reception.

## Gaps against wifi-sdr

See wifi-sdr `notes/mt7922-sdr.md`. Fixed by the hardware: PCIe 2.0 x1 (~373 MB/s), an internal card that
takes the host's Wi-Fi and Bluetooth.
