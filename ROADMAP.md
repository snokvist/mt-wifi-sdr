# Roadmap

Open ideas with the reason for each, what speaks against it and where it comes from, so that none gets lost. Results go to [FINDINGS.md](FINDINGS.md); an entry that is done or disproved moves to "Closed".
State: 2026-12-25. Cards: MT7922 (PCIe) unless another is named. "Calculated", "inferred" and "untested" mean just that.

**Rules:** every transmission needs the owner's OK each time, at the lowest power unless agreed otherwise. Never read or write registers that no scan of the card has shown: a missing address can hang it until
the power is cut. Trials of 1 to 2 minutes.

## A. Data link on the card's own 5 MHz Wi-Fi frames

**Where it stands.** With the vendor firmware and `driver/mt76-5mhz-frames.patch`, the card's own transmitter at a quarter of its clock sends clean 5 MHz wide Wi-Fi frames (method: [1], notes 03, 07, 10). One-way UDP to an RTL8812BU: 18,231 of 18,248
packets in 60 s at 5805 MHz, lowest power, short distance; up to 3.1 Mb/s of data at 6 Mb/s on air, 4.9 at 13.5 (item 1). **The card cuts the last symbol of every frame we measured**, so lengths should leave only tail bits there: (16 + 8 * bytes with
checksum) a multiple of the data bits per symbol. Write-up: FINDINGS "The card's own 5 MHz Wi-Fi frames" and
`evidence/2026-12-20-own-5mhz-frames/`.

1. **9, 12 and 13.5 Mb/s on air.** *Measured once, 2026-12-20, at short distance:* 32,027 of 32,109 packets in 47 s, up to 4.9 Mb/s of data. The receiver has to accept frames whose checksum is wrong in the last two bits only, probably because the card cuts the tail bits after it;
   without that, 5 to 16 % would have been lost (FINDINGS). [1]'s failures at 9 and 13.5 (notes/10; 104 bits of its 119-byte frames lie in the cut symbol) fit the cut as well (inferred). Programs that drop every frame with a wrong checksum need a change, or stay at 6 Mb/s.
2. **The way back.** *Works, measured once, 2026-12-20, at short distance:* one 8812BU at the far end sends and receives, a second one next to the MT7922 receives (`two.py`, FINDINGS).
   - Why not the MT7922 itself: it received no 5 MHz frame in any of seven settings (0 of 40 each, a second 8812BU 38 to 40). In four of the seven it took no frames at all, so there it may not have been listening; two of those
     were width classes without the pulse of B.1.
   - 7.5 to 14.8 % of the answers are lost while the MT7922 sends at 40 to 80 % load, mostly those that had to wait for one of its frames; why is not known. Sent twice, 7 ms apart, 2.75 % are lost at 80 % load, three times 0.75 % (measured once, at short distance). That may do for small packets
     that tolerate about 1 % loss and up to 20 ms delay, such as control commands; with three copies the loss there rises from 0.4 to 1.3 %. Not tried: a short wait after the MT7922's frame before answering, or pauses in its sending.
   - Then: repeats of lost packets there, with existing software. *Compared over a simulated link, 2026-12-20* (`arq.py`): RIST (librist, main profile) and SRT both bring the losses to 0 to 1 of 3847 packets at 0.4 % lost there and 14.6 % back, and to at most 0.3 % at 10 and 30 % with a 100 ms buffer.
     With 50 ms SRT lost somewhat fewer, and RIST once 14 in a row. RIST is the first choice for the real link, with 100 ms: it always started at once, while SRT's connection setup broke at times (4 to 5 s late in 2 of 18 runs, both at 10 and 30 %; also in 2 of 7 earlier ones, once at 0.4 and 14.6 %).
     RIST also needs fewer packets back, 26 to 74 a second against 80 to 103, but longer ones (about 100 bytes against 40). The price is the buffer's delay.
     *On air, once, 2026-12-20* (`two.py` with `RIST`, 3 Mb/s, 2 x 15 s, short distance, lowest power): all 8550 packets arrived, none wrong, median delay 104 ms, worst 108. As it was, no frame was lost there, so the repeats were tested by the second half: 252 frames thrown away at the far end (5 %, at random) and 20 lost on air, with 15 % of the answers lost.
     The cost: 7.5 % more frames there than data packets with nothing lost (only small control frames), 16 % with 5 % thrown away, and 21 and 49 packets a second back.
     RIST sends the computer's name (unless `cname` is set) and a network card's hardware address in clear text; its own encryption (`secret`, `aes-type`) hides both (checked over loopback). *On air with it, once, the same day:* again 8550 of 8550 packets, same delay, 24 frames lost there and 249 thrown away in the second half, 9.2 and 14.6 % lost back. Both ends need the same secret: a sender without it still sends both in clear text. Not shown: losses in bursts, range, higher load, a shorter buffer.
   - For telemetry, small packets that are soon replaced by newer ones, plain UDP does without RIST and its delay. *On air, once, 2026-12-20* (`two.py` with `TELEM=1`: 80 bytes, 50 a second each way at once, 1.5 Mb/s on air, 3 x 10 s, short distance, lowest power, not encrypted):
     there all 1497 packets arrived; back 498 of 501 sent once, all 501 sent twice and three times; median delay 1.4 ms, worst 10.6. Too few were lost to tell twice from three times.
   - Or ordinary 20 MHz Wi-Fi frames as the way back: the MT7922 took some with the register bits of the 5 MHz transmitter set and nothing sent (85 of other people's in about 1 s, `rx.py ctl`; how well it hears is not measured), so no extra adapter on its side.
     The other end would have to send at 20 MHz while its 8812BU listens at 5, so it has to switch or needs a second one. Not tried as a link, nor in the pauses between the MT7922's own frames.
   - Or SDR mode with a receiver in software (gr-ieee802-11 decoded these frames from a recording): not while the card sends, and switching takes seconds.
3. **Not tested yet:** range, higher power (each needs its own OK), other channels, HT frames with the right lengths.
4. **Frames stuck in the card.** Once 119 frames left in the queue went out 20 MHz wide when the mode was switched off.
   - The driver patch now waits for the queue and, if it doesn't empty, switches the transmitter off first. Untested with stuck frames, and it has two gaps: frames that come during the switch-off aren't held back, and if switching
     the transmitter off fails, it goes on. Close both before anybody else uses the driver, and the limits listed in FINDINGS (monitor mode only, one card, card reset). Suspend with the mode on is untested too.
   - The patch stays optional and out of the default build until then. Its receive experiment (`nb5_rx`) can go once the retest in B.1 is done or dropped. Choosing the rate of an injected frame
     has nothing to do with 5 MHz and could go to mt76 upstream.
5. **More reach.**
   - *2.5 MHz wide frames* (`0x83081000` [30:28] = 7): half the noise bandwidth, so about 3 dB (calculated). Against it: on the MT7921 only about 30 + N/2 of N symbols arrive, so long frames need padding for nearly twice the
     airtime and a checksum of their own; the longest seen took 17.3 ms ([1], notes/10). No receiver in hardware is known to us.
   - *LDPC, STBC over both antennas, or HE-ER*: the MT7921 sends all three at 5 MHz ([1], notes/10, which calls HE-ER the most robust). First check whether the 8812BU receives them at 5 MHz.
   - *Error correction over packets*, for example [wfb-ng](https://github.com/svpcom/wfb-ng) (not tried): only if losses matter. At short distance 0.09 % (up to 6 Mb/s on air) and 0.26 % (9 to 13.5) were lost without it.
6. **Sending and receiving on one card.**
   - MT7921: shown by [1] (notes/09, 10; USB card). A changed vendor firmware streams I/Q to the host between sends, the host decodes it. Two nodes: 54 to 59 of 60 pings with error correction, 0.2 to 0.4 s round trip.
   - MT7922: unlikely. Its firmware is encrypted, so it can't be changed the same way, and it loads a part at `0xe0200000`, where our capture ring lies.

## B. Cleaner transmit signal in SDR mode

**Where it stands.** Samples are held, so copies of the signal appear every 5 MHz, and the card's 17-tap filter is too short to remove the near ones (FINDINGS "TX filter"). It works for narrow signals; the 5 MHz frames of part A are the
cleaner way for data.

1. **Repeat the width class test with the pulse.** *3 to 4 s on air.*
   - Why: [2] takes the class in `0x83081000` [27:24] over with a pulse on `0x8300c008` and `0x8301c008` [31] (MT7921). Our SDR driver does so for the MT7921 only, and the tests of 2026-12-20 on the MT7922 (`evidence/2026-12-20-tx-width/`)
     wrote the class without it. "No effect" may mean that nothing was switched.
     The same goes for classes 4 and 5 in the receive test of A.2; repeating those sends nothing from the MT7922, but an 8812BU has to transmit.
   - Against it: [1] (notes/07) saw classes 4 to 6 change the MT7921's transmitter by writing the class alone. Low odds.
2. **Clock divider switched on while the tone runs**, and **other sources in `0x830ad4d8`**. Switched on before the start, the divider left no tone, only the weak carrier. Both need a driver change. Low odds.
3. **Send every signal at the highest rate.** *Host only, then a few seconds on air.* The biggest gain for the least work.
   - Why: a 1.6 MHz wide signal has its first copy at -30 dB when sent at 7.5 MS/s, at -17 dB at 2.5 MS/s, with the same SNR. Works at the vendor's bus clock too, up to 5.85 MS/s (there not measured).
   - To do: `sdr_tx.py` (and wifi-sdr, once it transmits with this card) takes the signal at its own rate and brings it to 5.85 or 7.5 MS/s with a filter.
4. **The carrier null after each start.** *A second of tone, and a receiver.*
   - Why: it moved by 9 DAC steps in Q between two starts; 25 instead of 34 dB SNR at 5 MS/s.
   - `evidence/2026-12-25-bus-clock/air.py` (set 4) measures it with an RTL8812BU in 1 s, to 0.1 step in simulation. To do: a tool of its own, and a way to give the driver the result instead of adding it to the samples.
   - Open: what moves it (the start itself, temperature, where the antennas are), and whether the card can measure it without a second receiver.
5. **The bus at 320 MHz for longer.** *Transmitter off.* An hour or more, a second card, and receiving at it. Only then think about making it the default; the owner decides.
6. **The first samples of a block**, up to 0.4 dB at 5 MS/s: they still leave up to about 10 cycles off. Small.
7. **Weaker than the lowest power step.** *Host only, then a few seconds on air.* Asked for by the owner.
   - Now: `TX_GAIN` only goes up, 0 to 80 in 0.12 dB steps, 9.5 dB in all; 0 is what nearly every test used. Below that only smaller samples help, 6 dB for every halving, and the carrier leak and the rounding to the DAC's steps stay as they are.
   - To do: a level in dB in `sdr_tx.py` that uses both; measure SNR and carrier from 0 down to -30 dB. Then look for a real attenuator in the A-die's transmit gain (not known whether we can reach one), which would keep the SNR.
8. **What sets the fixed 71 ns of a PHY store.** Probably the PHY's own clock. Without a known register this is a search among clock registers, with the risk of a hang. Low odds.
9. **The same measurement on an MT7915, if one is at hand.** Its firmware uses the same tone registers (`0x8308fc00/08/0c`, from an offline look). Transmitter off, time a PHY store at two bus clocks; 10 MS/s needs under 100 ns in all.
   Its second processor probably shares the bus (inferred), so that alone is no reason. Where its bus divider is, is not known.
10. **A feeder that sleeps instead of waiting busily.** *Transmitter off, then a few seconds on air.* First of the performance work the owner wants.
   - Why: at 7.5 MS/s the feeder takes 90 % of a CPU, mostly waiting between messages. That is why it can lose the CPU, and why it falls back to 16 words a message then.
   - Idea: queue a whole chunk (2048 words, 256 messages of 8) with one doorbell and sleep while the card works it off. The card takes about 1.25 M messages a second and 7.5 MS/s needs 0.94 M, so it sets the pace itself (inferred). Groups of 4 already
     ran at 7.5 MS/s with 81 % of a CPU, still waiting busily. To do: a queue longer than its 128 entries, a timer, then the CPU load, the held-up samples (`messages.patch`, `holdups.txt`) and runs with load on all CPUs.
   - Risk: messages in a row could hold up more samples than evenly spaced ones. At 7.5 MS/s a sample has only about 2 cycles to spare to catch up.
11. **Signal quality measured per change**: 8 against 16 words, evenly spaced against grouped, all at 320 MHz and in turns in one session. *A few seconds on air.*
12. **Where the ceiling is.** 7.53 MS/s is the program's loop (17 cycles), 8.42 the PHY store at 320 MHz, both measured. 480 MHz would give 9.9 M stores/s (calculated); never tried, not approved, and the loop would then need under 13 cycles a sample.

## C. Reading the MT7922's firmware

1. **Read the decrypted firmware from the card's memory.** *Own small project; can hang the card, so only with the owner's OK.*
   - Why: it would show how the card sets its bandwidth, clock and transmitter, instead of trying registers. For the MT7921, whose newer firmware isn't encrypted, readable code gave [1] its
     addresses and our port the grant hooks.
   - Precedent: [1] (notes/02) read an encrypted MT7921 build decrypted from a running card, over USB. [4] says reading memory helped against the MT7922's encryption, but publishes no result.
   - Obstacle: over PCIe the driver's address map has only two memory windows, `0x00400000` to `0x0041ffff` and `0x40000000` to `0x4000ffff`. Build 20260224103233 loads to `0x0091b000` (0x53790 bytes, the main program), `0x02015c00` (0x477d0),
     `0x00404400` (0x3bd0), `0x0210a000` (0x1fd0) and `0xe0200000` (0x179d0), all encrypted on disk. The windows reach the third
     and, if `0x40000000` shows `0xe0200000` as docs/quirks.md says, the first 64 KiB of the last. The vendor firmware's own read command returned 0 for memory on the MT7921.
   - Idea (ours, untested): load the vendor firmware, switch to SDR mode and let our own program read the rest. It works only if the memory survives the reset in between, and our program overwrites part of it.
   - Firmware dumps are MediaTek's: never commit them.
2. **Recordings next to normal Wi-Fi.** By its reading of the MT7921's firmware, [2] has a command (ext `0x56`) that starts a capture without the RF test mode. Untested on the MT7922. Gives short snapshots, no stream: a tool for checks, not a receiver.

## D. wifi-sdr's receiver and SoapySDR module

The only SoapySDR module for these cards since `soapy/` was removed here.

1. **Choice of chain at 80 MS/s.** *Done 2026-12-20, wifi-sdr #85:* a stream of channel 1 alone gets chain 1. Which chain hears better varies: beacons at 2437 MHz 13.5 dB on chain 0 and 19.2 on chain 1, a weak carrier 4 dB better on chain 0 (FINDINGS).
   Checked on the MT7922; left: the MT7921, and a switch in wsdr-studio.
2. **A flag when samples are lost on the card.** *Done 2026-12-20, wifi-sdr #85:* the program gets one overflow, checked with a provoked loss.
3. **160 MS/s for SoapySDR programs.** wifi-sdr's Receiver has it, its SoapySDR module doesn't list it. Good for looking at a wide spectrum only: about 58 % of the samples arrive.

## Closed: don't repeat without a new reason

- **10 MS/s through the tone's DC word (MT7922).** Neither DMA nor the second chain nor a faster bus gets there: 8.4 M stores/s at 320 MHz, 9.9 M calculated at 480 MHz (FINDINGS "Past 6 MS/s").
- **5 MHz frames in the MT7921's receiver** ([1], notes/03). On the MT7922 nothing came in the seven settings of A.2; only the retest in B.1 is left. For 10 MHz, [1] (notes/03) tried 1481 single register changes on the MT7921; none worked.
- **10 MHz wide frames from the card's own transmitter (MT7921).** It divides its clock by 1, 4 or 8, not by 2 ([1], notes/07).
- **[3], [5] and [6]** have nothing for this: no MT7922 patch, short captures on a phone chip, channel measurements on a router.

## Sources

Read on 2026-12-20 at these commits:

- [1] [n0p/mt7921-re](https://github.com/n0p/mt7921-re/tree/393616ccef6eac5614ac78a3b47c954004450fa5): MT7921AU firmware and narrowband work; `notes/`
- [2] [MtkWifiRev/Mtk79ICAP](https://github.com/MtkWifiRev/Mtk79ICAP/tree/573ce5416b101d84db83db41bcc22c16e7bb4df3): MT7921AU as SDR receiver; `driver/mt7921/iqstream.c`, `spectrum.h`
- [3] [MtkWifiRev/MtkMon](https://github.com/MtkWifiRev/MtkMon/tree/51991dc3624b06545b44464802e6065eb226eac8): building changed firmware
- [4] [MtkWifiRev/MtkWifiTools](https://github.com/MtkWifiRev/MtkWifiTools/tree/5876e71d413e409660adf34b15c6ebdc1285a0b5): firmware tools; `mapperremapper.c`, `barepatcher/`
- [5] [MtkWifiRev/MtkICAPtool](https://github.com/MtkWifiRev/MtkICAPtool/tree/d829596a88e66382b3afe0f6be1de0c15ff88037): captures on an MT6769 phone
- [6] [MtkWifiRev/MtkCSIdump](https://github.com/MtkWifiRev/MtkCSIdump/tree/276b4b0814a283dcbc6544a76033e0e37154f092): channel measurements on an MT7981 router
