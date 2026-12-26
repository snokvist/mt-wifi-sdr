# Streaming

A stream is one invocation of mailbox command 2. It holds the ICAP grant from start to
finish, runs ICAP circularly over its 256 KiB ring, and sends the ring to the host 8 KiB at a
time as MCU events on DMA0 TX0. The host's existing MCU event RX path receives them.

## Start (`sdr_stream_start()`)

1. If the frequency changed, tune; then apply the requested rate (`sdr_rf_rate()`). In this order: a band's
   table also resets the analog filter to 20 MHz.
2. Empty the host ring, reset the RX counters, clear the stop register `0x54000120`.
3. Write the packet limit (0 = until stopped) and the poll guard to the mailbox.
4. Record the current `MB_DONE`, mark the stream running, write command 2.

From here until the program finishes, SYSRAM is not readable and the host does not issue
mailbox commands.

## The stream loop (`stream:` in `sdr_fw.S`)

```mermaid
flowchart TD
    A["Take TX0: only if GLO_CFG busy bits clear<br/>TX on, RX off, interrupts masked"] --> B["Fill 4 descriptors and 4 event headers<br/>(data RAM)"]
    B --> C["Grant hooks(1), grant 0x88009004 |= 0x0f000000"]
    C --> E["Epoch: CR0 = 0x4f1, then 0x24f3<br/>wait for CR9 to restart below 0x1000"]
    E --> P{"Previous descriptor done?"}
    P -->|yes| S{"STOPREG == 'STOP'<br/>or limit reached?"}
    S -->|yes| R
    S -->|no| W{"2048 units (8 KiB)<br/>past the consumer?"}
    W -->|yes| Q["Point descriptor at ring block (seq - epoch) % 32<br/>header: seq, gaps, epoch, nonce; kick CPU index"]
    Q --> P
    W -->|"no, keep polling"| W
    P -.->|"poll gap > guard<br/>or backlog > 60 Ki units"| G["Gap: drain DMA, gaps++, new epoch"]
    W -.-> G
    G --> E
    R["Drain DMA, CR0 = 0x4f1 (EN kept)<br/>wait ROM ICAP status idle, hooks(0), release grant"] --> Z["Publish results at +0x340, MB_DONE++"]
```

### Flow control without a hardware read pointer

ICAP has no notion of a consumer; it overwrites the ring at the ADC rate. The program keeps
two counts in data RAM:

- **produced**: CR9 (the write cursor, 16 bits, in 4-byte units) is sampled on every poll and
  its forward distance, mod 65536, is added up.
- **consumed**: 2048 units for every descriptor the DMA engine has finished.

A packet is sent only when `produced - consumed >= 2048`, so the DMA never reads a block
ICAP has not finished. If the backlog reaches 61440 units (4 Ki units short of the 64 Ki-unit
ring) ICAP is about to lap the DMA. If the time between two polls exceeds the guard (half a
ring time: 750 us at 40 MSps), the program cannot prove it did not lap. Either case is a
**gap**: the program drains the in-flight descriptor, increments the gap counter, and
restarts ICAP at ring offset 0 with a new epoch. The host sees a gap as a jump in the
header's gap count, never as corrupted samples.

At 40 and 80 MSps the stream runs without gaps. At 160 MSps the 5 GT/s x1 link (about
373 MB/s usable here, against 640 MB/s produced) cannot keep up and the stream is gapped:
roughly 58 % of the samples arrive, in contiguous runs of 41 packets (83968 samples, 0.525 ms; all of 8878
in an 8 s run on a quiet PC, `evidence/2026-12-19-breaks/`).

### One descriptor in flight

The program keeps exactly one descriptor outstanding, so "consumed" is always exact: a block
counts as read only once the DMA index shows it done. This is a design choice for simple,
provable accounting rather than a measured limit. One in flight sustains 80 MSps (320 MB/s)
without gaps, so deeper queueing has not been needed.

## Event format

Each event is a connac2 MCU RX descriptor followed by the samples:

| Offset | Size | Contents |
|:--|:--|:--|
| 0 | 4 | `0x3800002c + 0x2000`: length and type bits the host's event path accepts |
| 8 | 4 | Gap count since the stream started |
| 12 | 4 | Sequence number at which the current epoch began |
| 24 | 4 | `0x38000014 + 0x2000` |
| 28 | 1 | EID `0xed` |
| 32 | 1 | Extended EID `0xf5` |
| 36 | 4 | Sequence number |
| 40 | 4 | Nonce from boot |
| 44 | 8192 | 2048 sample words |
| 8236 | 4 | Trailing word (DMA length granularity; ignored) |

The DMA descriptor uses two segments: the 44-byte header from data RAM and the payload
directly from the ICAP ring at `0xe0200000 + 8 KiB * ((seq - epoch) % 32)`. No copy is made
on the MCU.

The header values at offsets 0 and 24 were found empirically: they make the host's
`mt76` MCU RX path accept the buffer as an event. Their individual bit meanings are not
decoded.

An 8 KiB event spans five 2 KiB host RX buffers, and at 40 MSps about 20 000 arrive per
second, so the patch raises the MCU RX ring from its default to 512 entries in SDR mode.

## Host side

`mt7921_sdr_rx()` (`sdr_rx.c`) sees each MCU event before the normal handler. If EID and
extended EID match, it checks length, nonce and sequence, records the device gap count, and
copies the payload into the 64 MiB ring. If the ring has no room for a whole payload, the
payload is dropped and counted (`drops` in `MT7921_SDR_INFO`); partial payloads are never
written.

Each payload in the ring carries the number of its contiguous piece. The number goes up when a payload does not
continue the one stored before it (device gap, missing events, a full ring) and at every stream start.
`read()` stops at such a break, and `MT7921_SDR_BREAKS` returns the number for what the last `read()` returned:
compare it after each `read()`, before using the samples.

The receive NAPI threads run at real-time priority (`sdr_service_setup`): late ones cost samples.
The ring is single-producer (NAPI context) and single-consumer (`read()`), with free-running
32-bit head and tail byte counters published with acquire/release ordering.

`read()` blocks until data is available or the stream stops, and returns whole 32-bit words.
After `MT7921_SDR_STOP` it keeps returning buffered data, then 0.

## Stop (`sdr_stream_stop()`)

```mermaid
sequenceDiagram
    participant H as Host
    participant M as MCU (stream loop)
    H->>M: write 'STOP' to 0x54000120
    Note over M: checked once per packet
    M->>M: drain DMA, CR0 = 0x4f1, ROM status idle, hooks(0), release grant
    M-->>H: results at +0x340, MB_DONE + 1
    H->>H: poll canary and MB_DONE every 5 ms (3 s limit)
    H->>H: clear STOPREG, mark stopped, wake readers
```

`0x54000120` is `MT_WFDMA_DUMMY_CR`, a scratch register in the DMA block. It is writable by
the host and readable by the MCU while the grant is held, which SYSRAM is not.

While waiting, the host reads `MB_DONE`, `MB_STATE` and then the canary at `+0xbc`. Under
the grant, SYSRAM reads return a stale bus value rather than faulting, so a matching canary
read after the other two is what makes them trustworthy.

### Stream results (`+0x340`)

| Offset | Contents |
|:--|:--|
| `+0x340` | Packets sent |
| `+0x344` | Gaps |
| `+0x348` | Largest backlog seen, units |
| `+0x34c` | Longest poll interval, us |
| `+0x350` | End state: 1 stopped, 2 limit, 4 DMA timeout, 6 TX0 was busy, 10 ICAP never restarted |
| `+0x354` | MCU DMA error register `0x54000110` |
| `+0x358` | Duration, us |
| `+0x35c` | Units produced in the last epoch |

## Changes during a stream

| Operation | Needs the MCU | Behaviour while streaming |
|:--|:--|:--|
| `MT7921_SDR_TUNE` | no (SPI bridge only) | Applied live |
| `MT7921_SDR_GAIN` | yes (PHY registers) | Stream stopped, gain applied, stream restarted |
| rate change | yes | Application stops and restarts with the new rate |

## Transmit stream (`sdr_txs_start()`)

The other direction. `write()` puts int16 I/Q into a buffer of 262144 samples (`TX_AHEAD` keeps less waiting, for a short delay). The thread `sdr_tx` turns them into DC words, 2048 at a time (MT7921: 1024), and sends them to the ring in the
card's data RAM (24576 words, on the MT7921 20480: its data RAM ends earlier), which command 8 (DPLAY) plays. With nothing written it adds silence once the ring is three chunks below its fill, up to two below (MT7922 at 5 MS/s: from 18432 to 20480 words, MT7921: from 17408 to 18432; at lower rates it is filled less, `sdr_txs_fill()`). Every word carries its
lap's parity, so the program sees at each block of 4096 whether the next words are there. If not, it switches the transmitter off and ends: that is also
what happens when the thread or the PC stops. It also ends once it is 33 ms behind (end 3). Every 10 ms the thread looks at the A-die's `0x1a4` whether the PHY has switched the transmitter off by itself (end 7).

### Feeding the card

A chunk goes to the card in messages of 8 words. The thread queues 60 of them with one doorbell, sleeps until the next group is due by a fixed schedule and goes on (`sdr_pda_feed()`), so it needs about a fifth of a CPU instead of 80 to 90 %. Each message is two buffers of 4 words: with one the card at times moves several in a row, which holds up a sample by up to a whole period at 7.5 MS/s. A message takes the card 750 to 800 ns:
queued faster, they only wait there, so at 7.5 MS/s the card sets the pace, and a chunk takes at least 205 of its 273 us. Below 6.7 MS/s they are spaced at 150 % of the play rate (of 5 MS/s below that) on average; when the ring is a chunk below its usual lowest level they go as fast as the card takes them.
A held-up thread still ends the stream (end 4): the card looks ahead a block at a time. 2.2 ms at 7.5 MS/s and 3.3 at 5 went well every time. For that the driver works out the card's position from the clock between its reports (`sdr_txs_played()`).

### When a sample goes out

The program computes how many cycles of 128 MHz are left until the sample's time and jumps that far before the end of a row of nops, so the store leaves on its cycle (0.29 cycles rms, what rounding gives). The block's own work (ring wrap, check of the
next words, time limit, count) is cut into pieces between the first 23 samples of each 4096; those go out up to about 10 cycles off, and `late` doesn't count them. What the program can't see is the bus: a store that meets a message from the PC is up to
11 cycles late at 160 MHz and 6 at 320.

`mt7921e.sdr_tx_fast=1` (`SDR_TX_FAST=1 tools/sdr-up.sh`) raises the chip's bus from 160 to 320 MHz while the transmitter is on, and sets it back when it is off again (`sdr_tx_bus()`). A store then takes 15 instead of 21 cycles: cleaner at any rate, and up to
7.53 instead of 5.85 MS/s (streams; a single burst, fed at normal priority, stays at 5.85). It is an overclock: off by default, no reception at it. The MT7921's bus runs at 80 MHz, there it goes to 160: 5.85 instead of 3.95 MS/s. The numbers are in FINDINGS, "The play loop in the driver".

`MT7921_SDR_TX_NULL` moves the word that means zero, against the carrier: for the ring's first filling, for silence (rounded to whole DAC steps) and for every sample. `tools/tx_null.py` finds the value (not on the MT7921: there the carrier is stronger, wanders, and a correction measured in one place made packets worse in another).

**A frequency offset belongs in the LO.** Whatever carrier is left sits at the LO. `MT7921_SDR_TUNE` takes Hz, and transmitting is allowed up to 100 kHz beside a listed channel, so take the difference between the two ends' crystals out there and not by turning the
samples: then the leftover carrier stays at the signal's centre, where OFDM has an empty carrier. On the MT7921 this gave 15 to 20 dB (FINDINGS "The MT7921 transmits").

**Pick a rate the clock divides.** A sample's period is a whole number of 1/256 cycles of 128 MHz, so 5.8333 MS/s comes out 66 ppm off, 1.4 samples in 4 ms; 5.3333 MS/s is exactly 24 cycles, and the cleanest on the MT7921.

Samples are held until the next one, so the signal repeats at every multiple of the sample rate. **Send a narrow signal at a high rate** (`tools/sdr_tx.py` does): 1.6 MHz wide at 7.5 MS/s has its first copy at -30 dB and 6.7 MHz away, at 2.5 MS/s at -17 dB and 1.7 MHz away.
