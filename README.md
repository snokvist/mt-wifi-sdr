> **Moved, 2026-12-26: this is now the folder [`mediatek/` in snokvist/waybeam-sdr](https://github.com/snokvist/waybeam-sdr/tree/main/mediatek)**, with its whole history,
> beside the receiver library and the SoapySDR module that use it. New work goes there; this repository stays as it is.

> **mt-wifi-sdr** is a fork of [unstablerobotgf/mt7922-sdr](https://github.com/unstablerobotgf/mt7922-sdr)
> (imported at `ae3e810` through zrgravity's fork). Additions: Ubuntu 7.0 support (`driver/mt76-sdr-ubuntu-7.0.patch`,
> `MT76_PATCH`), `tools/nds32-binutils.sh`, **5 and 6 GHz (5150-6440 MHz; the MT7921 to 5945)** on A-die
> tables read from our own die (`driver/sdr_tables.h`), **both chains at once** (`MT7921_SDR_CHAIN` 2:
> 40 MS/s each, continuous) or either alone (40/80 MS/s continuous), **almost no zero runs** at frame starts
> (chain 0 CSD `+0x124`), and a benchmark against
> [wifi-sdr](https://github.com/snokvist/wifi-sdr), which also has the SoapySDR module for these cards. See STATUS.md and FINDINGS.md. The text below is
> upstream's and still describes 2.4 GHz only.
>
> **MT7921** (`14c3:7961`): receives at 40 and 80 MS/s on 2.4 and 5 GHz, both chains at once at 40 each; transmits up to 5.85 MS/s with `SDR_TX=1 SDR_TX_FAST=1 SDR_TX_MT7921=1` (experimental; FINDINGS "The MT7921 transmits").
>
> Tested on one MT7922 and one MT7921. The 5 and 6 GHz tables hold that die's calibration, so another card may need its own
> (`tools/adie_scan.sh`, `tools/gen_tables.py`). Transmitting is off unless the module is loaded with `SDR_TX=1`; it is experimental,
> its power was never measured, and keeping to the local radio rules is up to you.

# mt7922-sdr

Raw IQ capture from the MediaTek MT7922 (PCI `14c3:0616`, sold as the AMD RZ616) WiFi 6E
adapter, exposed as a character device; SoapySDR programs use it through wifi-sdr's module.

The vendor firmware is not loaded. A small NDS32 program is downloaded through the boot ROM
instead. It powers up the WF PHY, configures the in-chip capture block (ICAP), and streams
its ring buffer to the host over the existing MCU event DMA path. The host side is a patch to
the upstream `mt7921e` driver.

Tested on a Framework Laptop 16 (AMD Ryzen 7040 Series) with Linux 7.2.

https://github.com/user-attachments/assets/e588e4c8-e7f4-4daa-860c-82df044ef805

| | |
|:--|:--|
| Band | 2.4 GHz, tunable 2390 to 2500 MHz |
| Sample rates | 40, 80 MSps continuous; 160 MSps gapped (PCIe 2.0 x1 limit) |
| Format | 14-bit I/Q in 32-bit words (12 significant bits) |
| Gain | PHY AGC, or manual LNA (0..4), LPF (0..9), digital (-32..31) |
| Host interface | `/dev/mt7921_sdr` (read + ioctl), SoapySDR through [wifi-sdr](https://github.com/snokvist/wifi-sdr) |

> **Warning.** This replaces the WiFi firmware while it runs and writes analog front-end
> registers with values read from the vendor firmware on one specific die. The driver refuses
> to write anything unless the die ID and crystal trim match the device the tables came from
> (see [docs/quirks.md](docs/quirks.md#identity-gate)). Every register it writes is restored
> when the module is removed.

## How it fits together

```mermaid
flowchart LR
    subgraph chip["MT7922"]
        adie["A-die<br/>LNA, mixer, LPF, synth"] --> adc["ADC + digital<br/>front end"]
        adc --> icap["ICAP<br/>256 KiB ring"]
        icap -->|"8 KiB blocks"| dma["MCU DMA0 TX0"]
        mcu["WF MCU (NDS32)<br/>sdr_fw.S"] -.->|"grant, CR0,<br/>descriptors"| icap
        mcu -.-> dma
    end
    subgraph host["Linux host"]
        rx["mt7921-common<br/>sdr_rx.c"] --> ring["64 MiB ring"]
        ring --> dev["/dev/mt7921_sdr<br/>sdr_stream.c"]
        dev --> soapy["wifi-sdr<br/>SoapySDR module"]
        soapy --> app["SDR++, GNU Radio, ..."]
        ctl["mt7921e<br/>sdr_mcu.c, sdr_rf.c"]
    end
    dma -->|"PCIe, MCU event ring"| rx
    ctl -->|"mailbox (SYSRAM)"| mcu
    ctl -->|"SPI bridge"| adie
```

The host owns the A-die (through a host-visible SPI bridge) and the mailbox. The MCU owns
everything the host cannot reach: the PHY registers at `0x83xxxxxx`, the ICAP grant at
`0x88009004`, and the device side of the DMA engine.

## Quick start

Requirements: kernel headers and the `drivers/net/wireless/mediatek/mt76` source for the
running kernel; an NDS32 binutils build (`nds32le-elf-as`, `-ld`, `-objcopy`); Python 3. For the
check script: numpy.

```sh
tools/build.sh /path/to/linux/drivers/net/wireless/mediatek/mt76
sudo tools/sdr-up.sh               # WiFi and Bluetooth go away, /dev/mt7921_sdr appears
tools/sdr_check.py                 # rates, retune, gain, 802.11b beacon detection

# SoapySDR: build wifi-sdr with -DWSDR_SOAPY=ON (its README); device driver=wsdr,pid=0x0616 (MT7922) or pid=0x7961 (MT7921)

sudo tools/sdr-down.sh             # registers restored, WiFi and Bluetooth back
```

`build.sh` copies the mt76 tree to `build/`, applies `driver/mt76-sdr.patch`, adds the SDR
sources, assembles the firmware into `sdr_fw.h`, and builds `mt7921-common.ko` and
`mt7921e.ko` as external modules. Nothing is installed.

## Repository layout

```
driver/
  mt76-sdr.patch       hooks into upstream mt7921 (6 files, 20 lines)
  mt76-5mhz-frames.patch  optional, experimental: the card's own 5 MHz Wi-Fi frames (needs mt76-adie-read.patch)
  sdr.h                interface between mt7921-common and mt7921e
  sdr_rx.c             mt7921-common: "sdr" parameter, sample event consumer
  sdr_internal.h       state, register addresses, prototypes
  sdr_mcu.c            boot from ROM, mailbox commands, bring-up order
  sdr_rf.c             A-die bridge, undo log, stock state replay, tune, rate, gain
  sdr_stream.c         /dev/mt7921_sdr, stream start/stop, teardown
  sdr_stock_2g.h       vendor A-die state: 2.4 GHz band and channels 1..13
  mt7921_sdr_ioctl.h   user API
firmware/
  sdr_fw.S             the MCU program (ops command, stream command)
  build_fw.py          assembler driver, PDA checksum, header generator
tools/                 build, up/down, end-to-end check
docs/                  see below
LICENSE                which licence covers which path
LICENSES/              full texts: BSD-3-Clause-Clear, MIT
```

## Documentation

| Document | Contents |
|:--|:--|
| [architecture.md](docs/architecture.md) | Components, address spaces, who owns what |
| [bringup.md](docs/bringup.md) | Boot and bring-up, step by step, with the code for each step |
| [streaming.md](docs/streaming.md) | Stream command, event format, flow control, stop handshake |
| [rf.md](docs/rf.md) | Stock state replay, tuning, sample rate and filter width, gain |
| [teardown.md](docs/teardown.md) | Stop, undo log, module removal, recovery |
| [registers.md](docs/registers.md) | Register and mailbox reference |
| [quirks.md](docs/quirks.md) | Hardware quirks and lessons learned, with evidence |
| [ROADMAP.md](ROADMAP.md) | Open ideas with reasons, obstacles and sources |

## Status and limitations

- 2.4 GHz only. The A-die state is replayed from vendor readbacks; 5 and 6 GHz need their
  own tables (the method is in [rf.md](docs/rf.md#where-the-tables-come-from)).
- One chain (chain 0). One reader at a time.
- 160 and 320 MSps exceed the PCIe 2.0 x1 link; the stream restarts after each overrun.
- WiFi and Bluetooth are unavailable while SDR mode is loaded.
- Tables were captured on one device. The identity gate keeps them off other dies, but other
  MT7922 units with the same die ID have not been tested.

## Credits

- [BirriaSDR](https://github.com/luigifcruz/BirriaSDR) (Luigi Cruz): the approach of
  booting a custom program on the MT7961 MCU, the PDA download checksum, the A-die SPI bridge,
  and the ICAP capture configuration.
- [w1700k-sdr](https://github.com/h0m3us3r/w1700k-sdr): MT7996 ICAP CR0/CR10 bit maps and
  the PHY gain register layout, which match the MT7922.
- [openwrt-one-sdr](https://github.com/alphafox02/openwrt-one-sdr): MT7915 ICAP patch, used
  as a cross-reference.
- The upstream mt76 driver, which this patches.

## License

Copyright (c) 2026 unstablerobotgf. The kernel driver (`driver/`) is BSD-3-Clause-Clear,
matching the mt76 driver it extends; everything else is MIT. Portions derive from mt76
(MediaTek) and BirriaSDR (Luigi C.), whose notices are kept. Each file carries an SPDX tag;
see [LICENSE](LICENSE) and the texts in [LICENSES/](LICENSES/).
