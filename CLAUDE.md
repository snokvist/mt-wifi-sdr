# mt-wifi-sdr: agent instructions

Public fork of [zrgravity/mt7922-sdr](https://github.com/zrgravity/mt7922-sdr) (remote `upstream`,
imported at `ae3e810`). Goal: take the MT7922 as far as wifi-sdr takes the Realtek 88x2 parts (5 GHz,
both chains, clean capture), and use it as a benchmark for wifi-sdr. Read STATUS.md first, then
FINDINGS.md; LOG.md has the chronology. The upstream docs (`docs/`) describe the driver as imported.

## The hardware is the host's own Wi-Fi

The MT7922 at `02:00.0` (`14c3:0616`, `mt7921e`) is this PC's Wi-Fi (`wlp2s0`, secondary route; `enp3s0`
is the default) and its Bluetooth (USB `0e8d:0616`). `tools/sdr-up.sh` takes both away until
`tools/sdr-down.sh`.

- Ask the owner before the first `sdr-up.sh` of a session, and before anything that loads a modified
  `mt7921e` (the readback hook, below). Say what goes down and for how long.
- One owner at a time: if `/dev/mt7921_sdr` exists or `lsmod` shows our module (`modinfo -F filename
  mt7921e` points into a `build/`), another session has the card. Ask; don't take it.
- Always finish with `sdr-down.sh` and check that `wlp2s0` and `hci0` are back. A hung stream or a failed
  firmware reload can need a reboot, sometimes a cold boot (`docs/teardown.md`): tell the owner before
  risking it.
- Never `modprobe -r mt76` or touch `enp3s0`.
- The RTL8812BUs belong to wifi-sdr sessions: take `~/wifi-sdr/tools/coord.sh lock 8812bu claude "why"`
  and ask the owner first.

## Writing to the chip

- RX only, except owner-approved TX tests (`SDR_TX=1 tools/sdr-up.sh`, then `tools/sdr_tx.py`, which lists the channels; or `evidence/2026-12-18-tx/mt_tone.py`, only at 5805 MHz; each
  with the owner's OK, chain 0, lowest power, at most 8 s, the 8812bu lock taken). The driver doesn't limit a stream; `sdr_tx.py FILE` stops after 8 s of samples unless told otherwise, but the SECONDS of `sdr_tx.py -` count samples, not time: run it under `timeout -s INT N`. `tools/tx_null.py` transmits too (1.4 s). Its stop must pulse
  `RST_CTRL` (`0x83080014` = `0x38048`, then back): without it a weak carrier stays on until `sdr-down` (FINDINGS
  "TX"). Check that the channel used is quiet after (5805: `evidence/2026-12-18-tx/line5805.py`, which says nothing about the others; any:
  `steady()` in `evidence/2026-12-20-tx-channels/chair.py`) and finish with `sdr-down.sh`. RAM only: no efuse, no flash.
- Every A-die, TOP or PHY write goes through the driver's undo log (`sdr_rf.c`), so `rmmod` puts it back.
- State read from the vendor firmware is read with the vendor firmware running, read-only.
- Tables come from this die. The upstream 2.4 GHz tables come from the author's die; keep them as the
  default until ours are measured against them.

## Build (Ubuntu 7.0.0-48)

```sh
tools/nds32-binutils.sh                       # once; into .toolchain/nds32
# mt76 source of the running kernel, once (Ubuntu's, not upstream: mt76.ko stays loaded)
apt-get download linux-source-7.0.0=7.0.0-48.48   # then extract drivers/net/wireless/mediatek/mt76
                                                  # into .src/mt76-7.0.0-48
MT76_PATCH="$PWD/driver/mt76-sdr-ubuntu-7.0.patch $PWD/driver/mt76-adie-read.patch" \
  NDS32_CROSS=$PWD/.toolchain/nds32/bin/nds32le-elf- tools/build.sh .src/mt76-7.0.0-48
```

The A-die tables (`driver/sdr_tables.h`) are generated: `tools/adie_scan.sh` (stock mode, the build
above loaded without `sdr=1`; Wi-Fi goes to monitor mode while it runs), then `tools/gen_tables.py`.

## Tools

- `tools/fw_emu.py`: runs the assembled DPLAY on the PC and stops on any access outside its memory. Run it after every
  change to `firmware/sdr_fw.S`, before `sdr-up.sh`: a stray load hangs the card until a cold boot.

- `SDR_TX_FAST=1 tools/sdr-up.sh`: the chip's bus overclocked to 320 MHz (MT7921: 160) while transmitting (off by default; ask the owner like for any TX). Before any TX check that the channel is empty: an analog video transmitter was on 5805 MHz once.
- `tools/band_check.py MHZ...`: floor, frames, OFDM preambles and the beacon grid per centre frequency.
- SDR mode: `/sys/kernel/debug/mt7921_sdr/phy` ("ADDR CLEAR SET", not while streaming) and `rf`
  ("PORT REG [VALUE]") for experiments; writes are undone at `sdr-down.sh`. `play` streams host samples
  into the TX tone's DC word (program command 8; read it for the result, `dplay_stat` for the ring's margin); owner-approved TX tests
  only, via `evidence/2026-12-18-tx/mt_tone.py --play`. `evidence/2026-12-18-tx/bench.py` measures the link. Older scripts there that
  need `dac`, `bench`, `probe`, `copy` or `pda` run with the driver at `faf3024`.
- Stock mode with the readback build: `/sys/kernel/debug/ieee80211/phy*/mt76/adie` and `mcu_rr`.

Check `modinfo -F vermagic build/mt76/mt7921/mt7921e.ko` against `uname -r`. After a kernel update, get
the matching `linux-source` and rebuild.

## Working

- `sdr_check.py` and the scripts in `evidence/` need root for `/dev/mt7921_sdr`. Run Python with `-I`.
- Captures go to `captures/` (ignored) or the session scratchpad. Commit only small evidence: text,
  scripts, plots.
- Measured facts go in FINDINGS.md with the evidence path; mark what is inferred. LOG.md gets one dated
  entry per session. STATUS.md says where things stand and what is next.
- Nothing goes to `upstream` without the owner's OK.
