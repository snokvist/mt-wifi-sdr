/* SPDX-License-Identifier: BSD-3-Clause-Clear */
/* Copyright (c) 2026 unstablerobotgf */
/* /dev/mt7921_sdr: MT7922 and MT7921 IQ streaming. read() returns raw little-endian 32-bit words:
 * I in bits 29:16, Q in bits 13:0, 14-bit two's complement with bits 1:0 always zero. */
#ifndef __MT7921_SDR_IOCTL_H
#define __MT7921_SDR_IOCTL_H

#include <linux/ioctl.h>
#include <linux/types.h>

struct mt7921_sdr_start {
	__u32 rate_msps;	/* 40, 80, 160 or 320; above 80 exceeds PCIe 2.0 x1 and is gapped.
				 * MT7921: 40 or 80 (-EINVAL above) */
	__u32 freq_mhz;		/* 2390..2500, 5150..5945 (MT7922: ..6440) */
};

struct mt7921_sdr_info {
	__u64 packets, bytes;
	__u64 drops;		/* bytes lost to a full host ring */
	__u32 seq_gaps;		/* events missing between the device and the ring */
	__u32 dev_gaps;		/* device overruns: ICAP lapped the DMA and the stream restarted */
	__u32 bad_len, streaming, rate_msps, freq_mhz;
	__u32 chain;		/* 0, 1 or 2 (both), as MT7921_SDR_CHAIN set it */
};

/* manual = 0 hands gain back to the PHY's AGC. Steps are approximate (measured). */
struct mt7921_sdr_gain {
	__u32 manual;
	__u32 lna;		/* 0..4: 0, 7.6, 13.4, 20.2, 26.1 dB (measured, +-1.5).
				 * MT7921: 0..5: 0, 8.1, 14.1, 19.8, 26.4, 32.2 */
	__u32 lpf;		/* 0..8: 1.9 dB per step; 9 is 2.5 dB *below* 0 (measured) */
	__s32 digital;		/* -32..31, 1.0 dB per step (taps 4 / 5 only) */
};

#define MT7921_SDR_START	_IOW('S', 1, struct mt7921_sdr_start)
#define MT7921_SDR_STOP		_IO('S', 2)
#define MT7921_SDR_INFO		_IOR('S', 3, struct mt7921_sdr_info)
/* Stops and restarts a running stream around the change (a few ms gap). */
#define MT7921_SDR_GAIN		_IOW('S', 4, struct mt7921_sdr_gain)
/* Centre frequency in Hz, 2390..2500, 5150..5945 (MT7922: ..6440) MHz; retunes a running stream without
 * stopping it, except across bands, where it stops and restarts it (a PHY write). */
#define MT7921_SDR_TUNE		_IOW('S', 5, __u64)
/* 0 or 1: one antenna chain (capture tap 4 or 5, after the digital gain). 2: both chains, words
 * alternating chain 0, chain 1, each at rate_msps, taken before the digital gain (at digital +12 ~12 dB
 * below tap 4); 40 MSps each is 320 MB/s (continuous), 80 is gapped, 320 is refused. None has the
 * ~1.3 us zero runs at frame starts: bring-up clears chain 0 CSD 0x83000124 [27:24]. Applied at START:
 * stops and restarts a running stream. */
#define MT7921_SDR_CHAIN	_IOW('S', 6, __u32)

/* One transmit burst from chain 0 (the MT7921's A-die shows both ports sending), for owner-approved tests, only
 * with the module parameter mt7921e.sdr_tx=1 (-EPERM without; the MT7921 needs sdr_tx_mt7921=1 as well, and says -EOPNOTSUPP without either; on air it was tried at 5745 MHz only),
 * only with 2422, 2437, 2452, 5745, 5765, 5785, 5805 or 5825 MHz tuned, or up to 100 kHz beside them (TUNE; -ERANGE otherwise), at the power TX_GAIN set and for at most 8 s.
 * Not while a stream runs (-EBUSY). Blocks until the burst is over and the transmitter is off again, whatever ended it; a
 * signal ends it within a ring (24576 samples; MT7921 20480) / rate + a few ms (-EINTR, results filled in). -EIO: the transmitter
 * failed or went off by itself, the rest wasn't sent. START waits until 0.3 s after a burst: the samples are disturbed before that. */
struct mt7921_sdr_tx {
	__u64 samples;		/* user pointer: interleaved __s16 I, Q; full scale is 1/4 of the DAC's (9 bits + sign kept) */
	__u32 count;		/* samples */
	__u32 rate;		/* samples/s, 50000..5850000 (MT7921: 3950000, 5850000 with sdr_tx_fast=1; -EINVAL above); the card's is 2^15 * 10^6 / round(2^15 * 10^6 / rate) */
	/* results */
	__u32 played;
	__u32 elapsed_us;
	__u32 end;		/* 1 all played, 2 stopped, 3 time limit or 33 ms behind, 4 the host fed too slowly */
	__u32 late;		/* samples more than 125 ns late, but for the first 23 of each 4096, which aren't counted */
	__u32 ring_low;		/* fewest samples left in the card's buffer (of 24576; MT7921 20480) while more were to come */
	__u32 restarts;		/* times the transmitter had not come on and was started again */
};
#define MT7921_SDR_TX		_IOWR('S', 7, struct mt7921_sdr_tx)
/* Number of the contiguous piece the last read() returned from. read() never crosses a break (samples the card skipped,
 * events missing, a full host ring, a restart of the stream), it returns short there; same number as after the read()
 * before: the samples continue those. Only compare for equality: it counts on across streams and wraps. */
#define MT7921_SDR_BREAKS	_IOR('S', 8, __u32)
/* Transmit gain for the next bursts and streams: 0 (the lowest, and what every open() starts with) to 80, even steps of 0.12 dB, 9.5 dB in
 * all (measured with samples up to 1/4 of full scale; on the MT7921 about the same). -EINVAL above, on the MT7921 above mt7921e.sdr_tx_mt7921_power (default 0). */
#define MT7921_SDR_TX_GAIN	_IOW('S', 9, __u32)
/* Against the carrier: added to everything sent in the band that is tuned (-ERANGE where there is no transmitting), silence included, in 1/64 of a
 * DAC step, the unit of the samples; at most 128 steps (-EINVAL). Stays until sdr-down, for all programs. The best value differs from one start of SDR
 * mode to the next: tools/tx_null.py measures it. -EBUSY during a transmit stream. */
struct mt7921_sdr_tx_null {
	__s16 i, q;
};
#define MT7921_SDR_TX_NULL	_IOW('S', 13, struct mt7921_sdr_tx_null)

/* Transmit stream from chain 0, as long as wanted: TX_START (samples/s, as in struct mt7921_sdr_tx) switches the transmitter on,
 * write() takes interleaved __s16 I, Q (scaled as there), TX_STOP sends what is left and switches it off. Same conditions as
 * MT7921_SDR_TX, but up to 7530000 samples/s with mt7921e.sdr_tx_fast=1 (MT7921 5850000); until TX_STOP, START, TUNE, GAIN, CHAIN, TX and TX_START say -EBUSY. close() cuts the stream off.
 * Whenever nothing is written, silence goes out (the transmitter stays on and a weak carrier remains), and the next write()
 * follows up to a ring (24576 samples; MT7921 20480) later: so either keep writing for a continuous signal (gaps stays 0), or write packets when
 * there are any. A write() of up to 131072 samples has no silence inside. Only what is written ahead of time follows without a
 * gap: a rest of less than 2048 samples (MT7921 1024) may be filled up with silence at any moment. For a gap of an exact length write zeros.
 * After 10 s without a write() the stream ends; one written just then may be accepted and not sent: compare SAMPLES.
 * write() blocks until its samples fit into a buffer of 262144 (more than 131072 go in pieces) and no more than TX_AHEAD wait;
 * after EPOLLOUT 131072 fit.
 * -EPIPE: no stream, or it ended by itself (any end but 1): the transmitter is off then, TX_STOP and start again. After a failed
 * transfer (end 2 without a signal) TX_START says -EIO until sdr-down. */
struct mt7921_sdr_tx_result {
	__u64 samples;		/* taken from write() and sent on to the card */
	__u32 end;		/* 1 everything written was sent, 2 cut off (a signal, or a failed transfer), 3 the card fell behind,
				 * 4 the host fed too slowly, 5 no cycle counter, 6 nothing written for 10 s, 7 the transmitter
				 * went off by itself, 0 the card does not answer (-EIO) */
	__u32 gaps;		/* times silence went out between two samples written */
	__u32 late;		/* as in struct mt7921_sdr_tx */
	__u32 ring_low;		/* fewest samples left in the card's buffer (of 24576, below 4.3 MS/s fewer are kept there; MT7921 20480, 2.6 MS/s) */
};
#define MT7921_SDR_TX_START	_IOW('S', 10, __u32)
/* For a short delay: how many samples may still wait when write() lets the next ones in, 2048 to 262144 (no limit, what every open()
 * starts with). The last sample of a write() is on the air at most TX_AHEAD + its own length + what the card holds after write()
 * returns: 24576 samples at 5 MS/s, 18432 at 2.5, 16384 at 1 (just after TX_START 24576 at every rate; the MT7921 never holds more than 20480). A writer that comes late
 * leaves a gap sooner: at 5 MS/s give it a real-time priority, and at least 4096 (2048 leaves gaps). At any time. -EINVAL else. */
#define MT7921_SDR_TX_AHEAD	_IOW('S', 12, __u32)
/* A signal while it waits cuts the stream off (-EINTR, results filled in). -EPIPE without a stream. */
#define MT7921_SDR_TX_STOP	_IOR('S', 11, struct mt7921_sdr_tx_result)

#endif
