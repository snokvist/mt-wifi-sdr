// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 / MT7921 SDR mode: /dev/mt7921_sdr and the stream command. */

#include <linux/debugfs.h>
#include <linux/fs.h>
#include <linux/kthread.h>
#include <linux/pagemap.h>
#include <linux/poll.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include "sdr_internal.h"
#include "sdr_fw.h"
#include "../dma.h"

static struct mt7921_sdr *sdr_svc;	/* for mt7921e_sdr_shutdown(); one device at a time */

static bool sdr_pda_bad;
/* what the download messages are read from: prepared once, so a message costs one register write */
static void *sdr_pda_buf;
static dma_addr_t sdr_pda_dma;

/* The PDA may be re-armed only when the last FW_SCATTER is through. Its status (0x54000808 [7:0]: 0x25 done) alone
 * isn't enough: just after a send it still shows the previous chunk's 0x25. So first the host's FWDL ring must be
 * consumed, then the status read done. Re-arming too early crashed the ROM into WF bus death (2026-12-18). */
static int sdr_pda_idle(struct mt792x_dev *dev)
{
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	ktime_t now, end = ktime_add_ms(ktime_get(), 20);
	u32 idx, st, glo;

	if (sdr_pda_bad)
		return -EIO;
	/* The program's stream switches this DMA's host -> device direction off (bit 2) and leaves it off. Callers hold
	 * the lock with no stream running, so switch it on again; never while the engine is busy (bits 1, 3). */
	glo = mt76_rr(dev, 0x54000208);
	if (!(glo & BIT(2))) {
		if (glo & (BIT(1) | BIT(3))) {
			dev_err(dev->mt76.dev, "sdr: pda: DMA off but busy (%08x)\n", glo);
			sdr_pda_bad = true;
			return -EIO;
		}
		mt76_wr(dev, 0x54000208, glo | BIT(2));
	}

	do {
		now = ktime_get();	/* before the look: this thread may be held up for longer than that */
		idx = readl(&q->regs->dma_idx);
		st = mt76_rr(dev, 0x54000808);
		if (idx == q->head && (st & 0xff) == 0x25)
			return 0;
		udelay(1);
	} while (ktime_before(now, end));
	dev_err(dev->mt76.dev, "sdr: pda not idle: ring %u/%u status %08x\n", idx, q->head, st);
	sdr_pda_bad = true;	/* hands off until the modules are reloaded (sdr-down) */
	return -ETIMEDOUT;
}

/* One message: LEN bytes at OFF of sdr_pda_buf, as mt76_mcu_send_firmware() would queue them (FW_SCATTER has no header),
 * without its allocation, mapping and register read per message. mt76's own cleanup skips the unmapping. */
static int sdr_pda_queue(struct mt792x_dev *dev, u32 off, u32 len)
{
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	ktime_t end = ktime_add_ms(ktime_get(), 20);
	struct mt76_queue_entry *e;
	struct mt76_desc *d;

	while (q->queued + 2 >= q->ndesc) {		/* the ring is full: take back what is sent */
		bool late = ktime_after(ktime_get(), end);

		dev->mt76.queue_ops->tx_cleanup(&dev->mt76, q, false);
		if (late && q->queued + 2 >= q->ndesc)
			return -ETIMEDOUT;
	}
	spin_lock_bh(&q->lock);
	e = &q->entry[q->head];
	d = &q->desc[q->head];
	memset(e, 0, sizeof(*e));
	e->skip_buf0 = true;
	e->skip_buf1 = true;
	e->wcid = 0xffff;
	WRITE_ONCE(d->buf0, cpu_to_le32(lower_32_bits(sdr_pda_dma) + off));
	WRITE_ONCE(d->buf1, 0);
	WRITE_ONCE(d->info, 0);
	WRITE_ONCE(d->ctrl, cpu_to_le32(FIELD_PREP(MT_DMA_CTL_SD_LEN0, len) | MT_DMA_CTL_LAST_SEC0));
	q->head = (q->head + 1) % q->ndesc;
	q->queued++;
	wmb();
	writel(q->head, &q->regs->cpu_idx);
	spin_unlock_bh(&q->lock);
	return 0;
}

/* Before the modules go: never leave download messages half sent. They stay in the PCIe DMA, survive the WFSYS and PCI
 * bus resets, and the next driver's commands are never read ("Failed to get patch semaphore"; cold boot). Unlike
 * sdr_pda_idle() this switches the direction on even if the engine reads busy: there is nothing left to lose. */
static void sdr_pda_drain(struct mt792x_dev *dev)
{	/* returns with the buffer freed, unless the DMA may still read it */
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	u32 idx = readl(&q->regs->dma_idx);
	int i;

	if (idx == q->head)
		goto out;
	dev_warn(dev->mt76.dev, "sdr: pda: draining, ring %u/%u\n", idx, q->head);
	mt76_wr(dev, 0x54000208, mt76_rr(dev, 0x54000208) | BIT(2));
	for (i = 0; i < 200 && (idx = readl(&q->regs->dma_idx)) != q->head; i++)
		usleep_range(500, 1000);
	dev_warn(dev->mt76.dev, "sdr: pda: %s, ring %u/%u status %08x\n", idx == q->head ? "drained" : "STUCK",
		 idx, q->head, mt76_rr(dev, 0x54000808));
	if (idx != q->head)
		return;
out:
	dev->mt76.queue_ops->tx_cleanup(&dev->mt76, q, false);
	if (sdr_pda_buf)
		dma_free_coherent(dev->mt76.dma_dev, SDR_DPLAY_CHUNK * 4, sdr_pda_buf, sdr_pda_dma);
	sdr_pda_buf = NULL;
}

/* 5.85 MS/s: a DC store takes 21.6 cycles. 50 kS/s: the program looks at its deadline once per 4096 samples.
 * With the bus at 320 MHz (sdr_tx_fast) a store takes 15.2, and the program needs 17 to be exact: 7.53 MS/s */
#define SDR_DPLAY_MIN_PERIOD	5600
/* The MT7921's bus is slower: 4.20 M stores a second or 4.00, which of the two is settled each time the driver is loaded or the clock switched
 * (2026-12-25), so at most 3.95 MS/s. At 160 MHz 6.40 M: enough for this period. See sdr_chips[]. */
#define SDR_DPLAY_FAST_PERIOD	(17 * 256)
#define SDR_DPLAY_MAX_PERIOD	(128 * 256 * 20)

static u32 sdr_dplay_words = 24576;	/* the ring, set for the chip */
static u32 sdr_dplay_arm = SDR_DPLAY_CHUNK;	/* and a refill */

/* Words per message while DPLAY streams: one slows the program's DC stores (21.6 -> ~34 cycles), so its length sets how
 * far the program falls behind (it can't see it: the stores queue behind it on the bus). QPSK EVM at 5 MS/s, at a pace of 125:
 * 16 or 32 words 8.3-9.5 %, 8 words 6.3-6.7 %. Shorter ones run dry: the card takes about 1.25 M messages a second. debugfs dplay_chunk. */
static u32 sdr_dplay_chunk = 8;
/* How fast they follow each other, % of the play rate (of 5 MS/s below that). With dplay_batch 0 the thread waits busily between them, and
 * the kernel takes the CPU away for 50 ms when normal programs on it have got too little of it (fair server, 50 ms a second): the stream
 * ends. At 125 the thread needed 93 % at 5 MS/s, and with every CPU busy most streams broke off. debugfs dplay_pace. */
static u32 sdr_dplay_pace = 150;

/* Messages queued for one doorbell while DPLAY streams; the feeder sleeps until the next group is due. Waiting busily between single ones took 80 to 90 %
 * of a CPU at 5 to 7.5 MS/s, this about a quarter. 0: the old way. debugfs dplay_batch */
static u32 sdr_dplay_batch = 60;
#define SDR_PDA_MSG_NS	800		/* what a message takes the card, however short: queued faster they only wait there */

/* Queue LEN bytes in messages of PIECE bytes, sdr_dplay_batch at a time, GAP ns a message, and sleep in between and after the last. Takes back
 * what is sent by itself: these entries own nothing, and mt76's cleanup reads the index once for each.
 * Each message is two buffers of half its size, though they lie next to each other. With one buffer a few of the program's stores came through up to
 * 19 cycles late instead of 7, which cost 3 dB of SNR at 7.5 MS/s; probably the card then moves as many messages in a row as it has fetched ahead (4).
 * Fetching only 1 or 2 ahead helps too, but is too slow. */
static int sdr_pda_feed(struct mt792x_dev *dev, u32 len, u32 piece, u32 gap)
{
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	u32 batch = clamp(sdr_dplay_batch, 1u, (u32)q->ndesc / 2), off = 0, i, n, idx, size, half;
	ktime_t next = ktime_get(), end = ktime_add_ms(next, 20);

	while (off < len) {
		n = min(batch, DIV_ROUND_UP(len - off, piece));
		while (q->queued + n + 2 >= q->ndesc) {
			bool late = ktime_after(ktime_get(), end);

			idx = readl(&q->regs->dma_idx);
			spin_lock_bh(&q->lock);
			i = (idx + q->ndesc - q->tail) % q->ndesc;
			if (i <= q->queued) {
				q->tail = idx;
				q->queued -= i;
			}
			spin_unlock_bh(&q->lock);
			if (q->queued + n + 2 < q->ndesc)
				break;
			if (late)
				return -ETIMEDOUT;
			usleep_range(5, 10);
		}
		spin_lock_bh(&q->lock);
		for (i = 0; i < n; i++, off += piece) {
			struct mt76_queue_entry *e = &q->entry[q->head];
			struct mt76_desc *d = &q->desc[q->head];

			memset(e, 0, sizeof(*e));
			e->skip_buf0 = true;
			e->skip_buf1 = true;
			e->wcid = 0xffff;
			size = min(piece, len - off);
			half = size / 2;
			WRITE_ONCE(d->buf0, cpu_to_le32(lower_32_bits(sdr_pda_dma) + off));
			WRITE_ONCE(d->buf1, cpu_to_le32(lower_32_bits(sdr_pda_dma) + off + half));
			WRITE_ONCE(d->info, 0);
			WRITE_ONCE(d->ctrl, cpu_to_le32(FIELD_PREP(MT_DMA_CTL_SD_LEN0, half) | FIELD_PREP(MT_DMA_CTL_SD_LEN1, size - half) |
							MT_DMA_CTL_LAST_SEC1));
			q->head = (q->head + 1) % q->ndesc;
			q->queued++;
		}
		wmb();
		writel(q->head, &q->regs->cpu_idx);
		spin_unlock_bh(&q->lock);
		next = ktime_add_ns(next, gap * n);	/* not from now: a late wake-up is made up for, as fast as the card can */
		set_current_state(TASK_IDLE);
		schedule_hrtimeout(&next, HRTIMER_MODE_ABS);
	}
	return 0;
}

/* Host -> data RAM: aim the PDA once and send LEN bytes, as one message (PERIOD 0) or while DPLAY plays at PERIOD (1/256 cycle) as
 * spaced small ones. Waits for the last transfer first and for this one after, so on return the words are in place. */
static int sdr_pda_send(struct mt792x_dev *dev, u32 addr, const void *data, u32 len, u32 period)
{
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	u32 piece = period ? round_down(clamp_t(u32, sdr_dplay_chunk, 8, SDR_DPLAY_CHUNK), 8) * 4 : len;
	/* one by one, above 5.85 MS/s: 150 % once let the ring run dry after 8 s, 200 % did not */
	u32 pace = max(clamp(sdr_dplay_pace, 100u, 1000u), period < SDR_DPLAY_MIN_PERIOD && !sdr_dplay_batch ? 200u : 0u);
	u32 gap = div_u64((u64)piece / 4 * min(period, 6554u) * 3125, 1024 * pace);	/* ns */
	ktime_t next;
	u32 off, n;
	int err;

	if (len > SDR_DPLAY_CHUNK * 4)
		return -EINVAL;
	if (!sdr_pda_buf)
		sdr_pda_buf = dma_alloc_coherent(dev->mt76.dma_dev, SDR_DPLAY_CHUNK * 4, &sdr_pda_dma, GFP_KERNEL);
	if (!sdr_pda_buf)
		return -ENOMEM;
	err = sdr_pda_idle(dev);	/* after this nothing reads the buffer */
	if (err)
		return err;
	dev->mt76.queue_ops->tx_cleanup(&dev->mt76, q, false);
	memcpy(sdr_pda_buf, data, len);
	mt76_wr(dev, 0x54000800, addr);
	mt76_wr(dev, 0x54000804, len);
	if (period && sdr_dplay_batch) {
		err = sdr_pda_feed(dev, len, piece, max_t(u32, gap, SDR_PDA_MSG_NS));
		if (err) {
			sdr_pda_bad = true;	/* armed but not fed */
			return err;
		}
		return sdr_pda_idle(dev);
	}
	next = ktime_get();
	for (off = 0; off < len; off += n) {
		n = min(len - off, piece);
		while (period && ktime_before(ktime_get(), next))
			cpu_relax();
		next = ktime_add_ns(ktime_get(), gap);
		err = sdr_pda_queue(dev, off, n);
		if (err) {
			sdr_pda_bad = true;	/* armed but not fed */
			return err;
		}
	}
	return sdr_pda_idle(dev);
}

/* blocks of 4096 samples between two re-arms of the TX path by the program; 0: never. debugfs dplay_rearm, back to 0 after each play */
static u32 sdr_dplay_rearm;
/* The CPU cycle modulo 8 at which the program arms the TX path, against its samples' deadlines (sdr_fw.S, "ops"). On the MT7921 at 5.333 MS/s
 * four can be 8 dB noisier, X or X + 4. Which ones differs between sessions, probably with the offset of the CPU's clock to the bus. 1 was clean in all
 * three kinds of session met (0 of 142 starts poor); by the model (FINDINGS) it is the samples' own cycle and clean in all. Debugfs tx_arm, taken at each start. */
static u32 sdr_tx_arm = 1;
#define SDR_DPLAY_TAG	BIT(14)	/* spare bit of a ring word: the parity of its lap, how the program sees it is new */

/* debugfs dplay_stat: the fewest words left in the ring while more were to come, and the longest time between two looks at it */
static struct {
	ktime_t t0, last;
	u32 low, low_us, gap_ns, gap_us, gap_cpu;
} sdr_stat;

static int sdr_stat_show(struct seq_file *m, void *v)
{
	seq_printf(m, "low %u words at %u us\ngap max %u ns at %u us cpu %u\n", sdr_stat.low, sdr_stat.low_us,
		   sdr_stat.gap_ns, sdr_stat.gap_us, sdr_stat.gap_cpu);
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(sdr_stat);

static void sdr_stat_note(u32 level, bool more)
{
	ktime_t now = ktime_get();
	u32 ns = ktime_to_ns(ktime_sub(now, sdr_stat.last)), us = ktime_us_delta(now, sdr_stat.t0);

	if (more && level < sdr_stat.low) {
		sdr_stat.low = level;
		sdr_stat.low_us = us;
	}
	if (ns > sdr_stat.gap_ns) {
		sdr_stat.gap_ns = ns;
		sdr_stat.gap_us = us;
		sdr_stat.gap_cpu = raw_smp_processor_id();
	}
	sdr_stat.last = now;
}

/* By s->band: the tone's DC word that gives no carrier (I0, Q0), and the correction of the modulator's I/Q imbalance,
 * Q' = (QQ Q + QI I) / 16384. No transmitting in the 6 GHz band, sdr_tx_mhz[]. */
static const struct { s16 i0, q0, qq, qi; } sdr_tx_cal[] = {
	{ -1045, -16, 16938, 46 },	/* measured at 2437 MHz, FINDINGS "2.4 GHz" */
	{ -1024, -2, 15729, 164 },	/* at 5805 MHz, FINDINGS "TX" */
};

/* s16 I/Q (full scale 512 steps) as a DC word for the band that is tuned; 0 gives the null word */
static u32 sdr_tx_word(const struct mt7921_sdr *s, u32 x)
{
	s32 i = (s16)x, q = (s16)(x >> 16);

	q = (q * sdr_tx_cal[s->band].qq + i * sdr_tx_cal[s->band].qi + s->tx_null[s->band].q * 16384 + (1 << 19)) >> 20;
	i = (i + s->tx_null[s->band].i + 32) >> 6;
	return ((i + sdr_tx_cal[s->band].i0) & 0xfff) | ((q + sdr_tx_cal[s->band].q0) & 0xfff) << 16;
}

static void sdr_dplay_go(struct mt792x_dev *dev)
{
	memset(&sdr_stat, 0, sizeof(sdr_stat));
	sdr_stat.low = sdr_dplay_words;
	sdr_stat.t0 = sdr_stat.last = ktime_get();
	mt76_wr(dev, SDR_MAILBOX + SDR_MB_CMD, SDR_CMD_DPLAY);
}

/* DONE0: MB_DONE before sdr_dplay_go() */
static bool sdr_dplay_done(struct mt792x_dev *dev, u32 done0)
{
	return mt76_rr(dev, SDR_MAILBOX + SDR_MB_DONE) == done0 + 1 && mt76_rr(dev, SDR_MAILBOX + SDR_MB_CANARY) == SDR_CANARY;
}

static bool sdr_tx;
module_param(sdr_tx, bool, 0444);
MODULE_PARM_DESC(sdr_tx, "SDR mode: allow MT7921_SDR_TX and TX_START on the channels in sdr_tx_mhz (owner-approved tests only)");

/* The chip's bus, 960 / ([7:2] + 2) MHz: 160 as the vendor leaves it, which holds back the stores to the DC word (FINDINGS "Past 6 MS/s").
 * Raised only while the transmitter is on: 320 has run for minutes, not for days, and receiving at it was never tried. */
static bool sdr_tx_fast;
module_param(sdr_tx_fast, bool, 0444);
MODULE_PARM_DESC(sdr_tx_fast, "SDR mode: overclock the chip's bus while transmitting. MT7922, 160 to 320 MHz: cleaner, and up to 7.53 instead of 5.85 MS/s. MT7921, 80 to 160 MHz: up to 5.85 instead of 3.95 (experimental)");
#define SDR_BUS_CLK		0x81026004
#define SDR_BUS_DIV		GENMASK(7, 2)

/* debugfs tx_dry: TX and TX_START do everything but switch the transmitter on, also without sdr_tx. For tests without a signal */
static bool sdr_tx_dry;

static bool sdr_tx_mt7921;
module_param(sdr_tx_mt7921, bool, 0444);
MODULE_PARM_DESC(sdr_tx_mt7921, "SDR mode: with sdr_tx, also let the MT7921 transmit (experimental; without it only dry)");
static uint sdr_tx_mt7921_power;
module_param(sdr_tx_mt7921_power, uint, 0444);
MODULE_PARM_DESC(sdr_tx_mt7921_power, "SDR mode: the highest transmit strength the MT7921 may be asked for, 0 to 80, in 0.12 dB; default 0");

/* May the transmitter be switched on? */
static bool sdr_tx_air(const struct mt7921_sdr *s)
{
	return sdr_tx && !sdr_tx_dry && (!s->chip->mt7961 || sdr_tx_mt7921);
}

/* Does the A-die transmit? Bit 5 of its 0x1a4: port 1's on the MT7922; the MT7921 sets both ports' (idle 1d4 / 054, sending 1f4 / 074), so both have to be there */
static bool sdr_tx_adie_on(struct mt7921_sdr *s)
{
	return sdr_rf_rd(s, 1, 0x1a4) & BIT(5) && (!s->chip->mt7961 || sdr_rf_rd(s, 0, 0x1a4) & BIT(5));
}

static unsigned long sdr_tx_look;	/* jiffies of the next look */

/* For the feeders, while the program plays: has the PHY switched the transmitter off by itself? The A-die tells. Not seen since
 * the card's receiver is off (results.txt 106), but the rest of the signal would be lost unnoticed. Looks every 10 ms, also when
 * dry, for the timing; with sdr_tx=1, tx_dry taken back during a dry stream makes it look like a loss. */
static bool sdr_tx_lost(struct mt7921_sdr *s)
{
	if (time_before(jiffies, sdr_tx_look))
		return false;
	sdr_tx_look = jiffies + HZ / 100;
	if (sdr_tx_adie_on(s))
		return false;
	udelay(50);		/* longer than the dip of a re-arm */
	/* s->err: the bridge doesn't answer, which says nothing; no more looks in this play then. +40: the program itself, at its end */
	return !sdr_tx_adie_on(s) && !s->err && !mt76_rr(s->dev, SDR_MAILBOX + SDR_MB_DAC + 40) &&
	       sdr_tx_air(s);
}

/* Feed DPLAY (program command 8) until it is done: prime the ring, start it, refill as it frees room. LOOP: SRC is exactly
 * one ring and repeats, without any transfer while it plays. IQ: SRC is s16 I/Q, else ready DC words. Called with the lock held
 * and the mailbox set up. */
static int sdr_dplay(struct mt7921_sdr *s, const u32 __user *src, u32 count, u32 period, u32 maxus, u32 null, u32 *buf, bool loop, bool iq)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, wr = 0, done = mt76_rr(dev, mb + SDR_MB_DONE), k;
	bool started = false, stopped = false;
	u32 pad, i, level;
	unsigned long limit = msecs_to_jiffies(maxus / 1000 + 1000), end = jiffies + limit;
	int err, ret = 0;

	for (;;) {
		if (started && sdr_dplay_done(dev, done)) {
			if (stopped && mt76_rr(dev, mb + SDR_MB_DAC + 40) == 4)
				mt76_wr(dev, mb + SDR_MB_DAC + 40, 2);	/* the program calls it an empty ring */
			return ret;
		}
		if (time_after(jiffies, end)) {
			if (!started)		/* the program knows nothing of it yet */
				return -ETIMEDOUT;
			dev_err(dev->mt76.dev, "sdr: dplay not done (phase %#x): TX may be on until sdr-down\n",
				mt76_rr(dev, mb + SDR_MB_PHASE));
			s->dead = true;
			return -EIO;
		}
		if (started && iq && !ret && !stopped && sdr_tx_lost(s)) {
			dev_err(dev->mt76.dev, "sdr: tx: the transmitter went off\n");
			ret = -EIO;
		}
		if (started && !stopped && (ret || signal_pending(current))) {
			/* feeding stops, so the program runs out within a ring; a repeated ring gets the wrong tag */
			for (k = 0; loop && k < SDR_DPLAY_CHUNK; k++)
				buf[k] = SDR_DPLAY_TAG | null;
			if (loop)
				sdr_pda_send(dev, SDR_DPLAY_RING, buf, SDR_DPLAY_CHUNK * 4, 0);
			stopped = true;
		}
		k = min_t(u32, count - wr, SDR_DPLAY_CHUNK);
		pad = round_up(k, 32);	/* the PDA never finishes a 4-byte transfer; 128-byte units are tested */
		level = wr - mt76_rr(dev, mb + SDR_MB_DAC + 48);
		if (started)
			sdr_stat_note(level, k);
		if (!stopped && k && level + pad <= sdr_dplay_words) {
			memset(buf + k, 0, (pad - k) * 4);
			err = copy_from_user(buf, src + wr, k * 4) ? -EFAULT : 0;
			for (i = 0; iq && i < k; i++)
				buf[i] = sdr_tx_word(s, buf[i]);
			for (i = 0; i < pad; i++)
				buf[i] = (buf[i] & ~SDR_DPLAY_TAG) | (wr / sdr_dplay_words % 2 ? SDR_DPLAY_TAG : 0);
			if (!err)
				err = sdr_pda_send(dev, SDR_DPLAY_RING + 4 * (wr % sdr_dplay_words), buf, pad * 4,
						   started ? period : 0);
			if (err) {
				ret = err;
				if (!started)
					return ret;
				continue;
			}
			wr += k;
			continue;
		}
		if (!started) {			/* the ring is full, or holds everything */
			sdr_dplay_go(dev);
			started = true;
			end = jiffies + limit;
			continue;
		}
		usleep_range(50, 100);
	}
}

/* play: after the host has started the TX tone (debugfs phy), write one buffer: a header { 'PLYD', PERIOD (1/256 cycle of the
 * 128 MHz core clock), MAXUS, NULL } (u32 LE) and then the samples as ready DC words (I [11:0], Q [27:16]). Header 'PLYL':
 * exactly one ring (24576 words), repeated for MAXUS - 100 ms. Blocks until the program is done, which then turns TX off by
 * itself and leaves NULL in the DC word; a signal stops the feeding, so it ends within a ring (4.9 ms at 5 MS/s).
 * Read: "played elapsed end late16 worst sum" of the last one (end 1 count, 2 stopped, 3 deadline, 4 ring empty, 5 no cycle
 * counter; elapsed in us; samples 16+ cycles late; worst lateness in 1/256 cycle; sum of the words played). */
static u32 sdr_play_res[6];

static ssize_t sdr_dbg_play_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[80];
	int len = scnprintf(buf, sizeof(buf), "%u %u %u %u %u %u\n", sdr_play_res[0], sdr_play_res[1], sdr_play_res[2],
			    sdr_play_res[3], sdr_play_res[4], sdr_play_res[5]);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

#define SDR_TX_RST	0x83080014	/* RST_CTRL: without this pulse a weak carrier stays on */
#define SDR_TX_RSTOFF	0x00038048

/* The registers the program writes once it has played, before it says done: {address, value}. No other command until then. */
static void sdr_play_after(struct mt792x_dev *dev, const u32 (*ops)[2], int n)
{
	u32 mb = SDR_MAILBOX + SDR_MB_OPS;
	int i;

	for (i = 0; i < n; i++, mb += 20) {
		mt76_wr(dev, mb, ops[i][0]);
		mt76_wr(dev, mb + 4, ~0u);
		mt76_wr(dev, mb + 8, ops[i][1]);
	}
	mt76_wr(dev, mb, 0);
}

/* DPLAY's mailbox. COUNT 0: endless, MAXUS is then how far the program may fall behind. */
static void sdr_play_setup(struct mt7921_sdr *s, u32 period, u32 count, u32 maxus, u32 null, u32 tag)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX + SDR_MB_DAC;
	int i;

	for (i = 32; i <= 76; i += 4)		/* the results; +44 and +52 follow */
		mt76_wr(dev, mb + i, 0);
	mt76_wr(dev, mb + 0, sdr_tx_air(s) ? sdr_dplay_rearm : 0);	/* a dry play leaves TX_ARM alone */
	mt76_wr(dev, mb + 8, null & 0xfff);
	mt76_wr(dev, mb + 12, (null >> 16) & 0xfff);
	mt76_wr(dev, mb + 16, period);
	mt76_wr(dev, mb + 20, count ?: SZ_1M);
	mt76_wr(dev, mb + 24, maxus);
	mt76_wr(dev, mb + 28, count ? 0 : 4096);
	mt76_wr(dev, mb + 52, count ? 0 : period * (4096 / 256));
	mt76_wr(dev, mb + 44, tag);
	sdr_dplay_rearm = 0;	/* set it before each play: a tone-off run must leave TX_ARM alone */
}

static struct task_struct *sdr_txs_task;	/* a transmit stream runs (below): the program is busy */

/* Set DPLAY up, play, and collect the results in sdr_play_res. With the lock held. */
static int sdr_play(struct mt7921_sdr *s, const void __user *src, u32 count, u32 period, u32 maxus, u32 null, bool loop, bool iq)
{
	static const u8 res[] = { 32, 36, 40, 60, 64, 76 };
	static const u32 pulse[][2] = { { SDR_TX_RST, SDR_TX_RSTOFF }, { SDR_TX_RST, 0 } };
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX + SDR_MB_DAC, *buf;
	int i, ret;

	if (!s->up || s->streaming || s->dead || sdr_txs_task)
		return s->dead ? -EIO : -EBUSY;
	buf = kmalloc(SDR_DPLAY_CHUNK * 4, GFP_KERNEL);
	if (!buf)
		return -ENOMEM;
	if (!iq)		/* debugfs; a transmission has its own list (sdr_tx_begin) */
		sdr_play_after(dev, pulse, ARRAY_SIZE(pulse));
	sdr_play_setup(s, period, loop ? max(1U, (u32)div_u64((u64)(maxus - 100000) * 128 * 256, period)) : count, maxus, null,
		       loop ? 0 : SDR_DPLAY_TAG);
	ret = sdr_dplay(s, src, count, period, maxus, null & 0x0fff0fff, buf, loop, iq);
	for (i = 0; i < ARRAY_SIZE(res); i++)
		sdr_play_res[i] = mt76_rr(dev, mb + res[i]);
	kfree(buf);
	return ret;
}

static ssize_t sdr_dbg_play_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	u32 hdr[4], count;
	bool loop;
	int ret;

	if (n < sizeof(hdr) + 4 || (n - sizeof(hdr)) % 4 || copy_from_user(hdr, ub, sizeof(hdr)))
		return -EINVAL;
	count = (n - sizeof(hdr)) / 4;
	loop = hdr[0] == 0x4c594c50;
	if ((hdr[0] != 0x44594c50 && !loop) || hdr[1] < SDR_DPLAY_MIN_PERIOD || hdr[1] > SDR_DPLAY_MAX_PERIOD ||
	    !hdr[2] || hdr[2] > 8000000 || (loop && (count != sdr_dplay_words || hdr[2] <= 100000)))
		return -EINVAL;
	mutex_lock(&s->lock);
	ret = sdr_play(s, ub + sizeof(hdr), count, hdr[1], hdr[2], hdr[3], loop, false);
	mutex_unlock(&s->lock);
	return ret ? ret : n;
}

static const struct file_operations sdr_dbg_play_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_play_read, .write = sdr_dbg_play_write,
	.llseek = default_llseek,
};

/* The vendor firmware's TxTone sequence (as github.com/n0p/mt7921-re decompiled it) for chain 0, frequency bin 0.
 * FINDINGS "TX". Each register goes back to its value from before when the burst ends. */
#define SDR_TX_RXOFF	BIT(9)		/* ARB_SCR, the first entry */
#define SDR_TX_TONE	0x8308fc00
#define SDR_TX_DC	0x8308fc08
#define SDR_TX_POWER	0x8300c508	/* chain 1: + 0x10000 */
#define SDR_TX_POWER_MAX	80		/* the highest one tested */
#define SDR_TX_GO	BIT(30)
static const u32 sdr_tx_on[][3] = {
	{ 0x820e3000, 0, SDR_TX_RXOFF },	/* MAC receiver off: when it wakes up, as after every RST_CTRL pulse, it takes the radio from TX */
	{ 0x8300c000, ~0u, 0x00274027 }, { 0x8301c000, ~0u, 0x00274027 },
	{ 0x830ad4d0, ~0u, 0x111f1f01 }, { 0x830ad4d8, ~0u, 0x111f1f00 },
	{ SDR_TX_POWER, 0x00ff0000, 0x80008000 }, { SDR_TX_POWER + 0x10000, 0x00ff0000, 0x80008000 },	/* [23:16]: s->tx_power */
	{ SDR_TX_DC, ~0u, 0 },		/* the band's null word */
	{ 0x8308fc0c, ~0u, 0x00010122 },
	{ SDR_TX_TONE, ~0u, 0x80830000 },						/* on, not yet GO */
	{ 0x8300d008, 0xffff, 0x1dd0 }, { 0x8301d008, 0xffff, 0x1d90 },
	{ 0x83080004, ~0u, 0x00ffffff }, { 0x83080008, ~0u, 0x00ffffff },
	{ 0x83090004, ~0u, 0x00ffffff }, { 0x83090008, ~0u, 0x00ffffff },
	{ 0x8308fc20, ~0u, 1 }, { 0x8309fc20, ~0u, 1 },
	{ 0x8308fc0c, 0, 1 }, { 0x8308fc0c, 1, 0 },					/* load pulse */
	{ SDR_TX_TONE, 0, SDR_TX_GO },
};
/* Where transmitting is allowed, MHz: channels whose A-die state is in sdr_2g_val or sdr_5g_val. One sdr_tx_cal a band
 * does (FINDINGS "Transmit channels", "2.4 GHz"). */
static const u16 sdr_tx_mhz[] = { 2422, 2437, 2452, 5745, 5765, 5785, 5805, 5825 };
#define SDR_TX_OFF_HZ	100000	/* and this far from them: takes out the crystals' difference in the LO, so that the carrier leak stays at the signal's centre */

/* What switches TX off: every register back, last one first, then the RST_CTRL pulse. BEFORE[i] belongs to sdr_tx_on[i], the
 * last one to RST_CTRL. Returns how many. */
static int sdr_tx_off_ops(const u32 *before, u32 (*ops)[2])
{
	int i, j, n = 0;

	BUILD_BUG_ON(ARRAY_SIZE(sdr_tx_on) - 3 + 2 > SDR_MAX_OPS);	/* 3 entries repeat a register */
	for (i = ARRAY_SIZE(sdr_tx_on) - 1; i >= 0; i--) {
		for (j = 0; j < i && sdr_tx_on[j][0] != sdr_tx_on[i][0]; j++)
			;
		if (j < i)		/* listed before: written back there, once */
			continue;
		ops[n][0] = sdr_tx_on[i][0];
		ops[n++][1] = before[i];
	}
	ops[n][0] = SDR_TX_RST;
	ops[n++][1] = SDR_TX_RSTOFF;
	ops[n][0] = SDR_TX_RST;
	ops[n++][1] = before[ARRAY_SIZE(sdr_tx_on)];
	return n;
}

/* Everything is tried, whatever fails. The program has done the same by itself if it played. */
static int sdr_tx_off(struct mt7921_sdr *s, const u32 *before)
{
	u32 ops[SDR_MAX_OPS][2];
	int i, n = sdr_tx_off_ops(before, ops), bad = 0;

	for (i = 0; i < n; i++) {
		s->err = 0;
		if ((sdr_mcu_op(s, ops[i][0], ~0u, ops[i][1]) != ops[i][1] && i != n - 2) || s->err)
			bad++;
	}
	s->tx_end = ktime_get();
	if (bad)
		dev_err(s->dev->mt76.dev, "sdr: tx: %d registers not back: TX may be on until sdr-down\n", bad);
	return bad ? -EIO : 0;
}

/* The bus clock up before a transmission and back after it; nothing without sdr_tx_fast. Tried whatever failed before. A value it
 * doesn't know is left alone. If FAST fails, the clock is back, or no command gets through any more (dead). If it can't be set back, nothing
 * else may run at an unknown clock: dead as well, and the undo log tries again at sdr-down. */
static int sdr_tx_bus(struct mt7921_sdr *s, bool fast)
{
	const u32 vendor = FIELD_PREP(SDR_BUS_DIV, s->chip->bus), want = fast ? FIELD_PREP(SDR_BUS_DIV, s->chip->bus_fast) : vendor;
	const u32 mhz = 960 / (FIELD_GET(SDR_BUS_DIV, want) + 2);
	u32 v;

	if (!sdr_tx_fast)
		return 0;
	s->err = 0;
	if (fast) {
		v = sdr_mcu_op(s, SDR_BUS_CLK, 0, 0);
		if (s->err || (v & SDR_BUS_DIV) != vendor) {
			dev_err(s->dev->mt76.dev, "sdr: tx: the bus clock is not as expected (%08x, err %d)\n", v, s->err);
			return -EIO;
		}
		sdr_undo_note(s, SDR_UNDO_MCU, 0, SDR_BUS_CLK, v);
		if (s->undo_full)
			return -ENOSPC;
	}
	v = sdr_mcu_op(s, SDR_BUS_CLK, SDR_BUS_DIV, want);
	dev_dbg(s->dev->mt76.dev, "sdr: tx: bus clock register %08x, %u MHz wanted\n", v, mhz);
	if (!s->err && (v & SDR_BUS_DIV) == want)
		return 0;
	dev_err(s->dev->mt76.dev, "sdr: tx: bus clock register %08x after setting it to %u MHz (err %d)\n", v, mhz, s->err);
	if (fast)
		sdr_tx_bus(s, false);
	else
		WRITE_ONCE(s->dead, true);
	return -EIO;
}

/* The program's period (1/256 cycle) for RATE, or why there can't be a transmission now */
static int sdr_tx_period(struct mt7921_sdr *s, u32 rate)
{
	int i;

	if (!sdr_tx_air(s) && !sdr_tx_dry)
		return s->chip->mt7961 ? -EOPNOTSUPP : -EPERM;
	for (i = 0; i < ARRAY_SIZE(sdr_tx_mhz) && abs_diff(s->hz, sdr_tx_mhz[i] * 1000000ULL) > SDR_TX_OFF_HZ; i++)
		;
	if (i == ARRAY_SIZE(sdr_tx_mhz))
		return -ERANGE;
	if (rate < 50000 || rate > (sdr_tx_fast ? s->chip->tx_max_fast : s->chip->tx_max))
		return -EINVAL;
	if (s->streaming || s->dead)
		return s->dead ? -EIO : -EBUSY;
	return max_t(u32, DIV_ROUND_CLOSEST_ULL(128000000ULL * 256, rate),
		     sdr_tx_fast && !s->chip->mt7961 ? SDR_DPLAY_FAST_PERIOD : SDR_DPLAY_MIN_PERIOD);
}

/* Transmitter on, without a signal yet. BEFORE is for sdr_tx_off(), which has been called already if this fails. */
static int sdr_tx_begin(struct mt7921_sdr *s, u32 *before, u32 *restarts)
{
	const bool dry = !sdr_tx_air(s);		/* (debugfs may change between two looks) */
	u32 ops[SDR_MAX_OPS][2];
	int i, ret, err;

	s->err = 0;
	for (i = 0; i < ARRAY_SIZE(sdr_tx_on); i++)
		before[i] = sdr_mcu_op(s, sdr_tx_on[i][0], 0, 0);
	before[i] = sdr_mcu_op(s, SDR_TX_RST, 0, 0);
	if (s->err)
		return -EIO;
	/* The MT7921: only from the state it was found in (2026-12-25), entry by entry of sdr_tx_on[] */
	if (!dry && s->chip->mt7961) {
		static const u32 idle[] = { 0xf0007100, 0xc0c80806, 0xc0c80806, 0x01010101, 0x01010101, 0, 0, 0, 0, 0, 0x1d10, 0x1d10,
					    0x3840, 0x3840, 0x3840, 0x3840, 0, 0, 0, 0, 0 };

		BUILD_BUG_ON(ARRAY_SIZE(idle) != ARRAY_SIZE(sdr_tx_on));
		for (i = 0; i < ARRAY_SIZE(idle); i++)
			if (before[i] != idle[i]) {
				dev_err(s->dev->mt76.dev, "sdr: tx: %08x is %08x, not %08x: nothing sent\n", sdr_tx_on[i][0], before[i], idle[i]);
				return -EBUSY;
			}
		if (s->tx_power > min_t(u32, sdr_tx_mt7921_power, SDR_TX_POWER_MAX))
			return -ERANGE;
	}
	/* Left over from something that failed or was killed: "before" would switch it on again at the end */
	if (before[0] & SDR_TX_RXOFF || sdr_mcu_op(s, SDR_TX_TONE, 0, 0) & SDR_TX_GO || s->err) {
		dev_err(s->dev->mt76.dev, "sdr: tx: not in the idle state, no burst: run sdr-down\n");
		return s->err ? -EIO : -EBUSY;
	}
	ret = sdr_tx_bus(s, true);
	if (ret)
		return ret;
	mt76_wr(s->dev, SDR_MAILBOX + SDR_MB_DAC + 84, sdr_tx_arm & 7);
	for (*restarts = 0; !dry; ++*restarts) {
		for (i = 0; i < ARRAY_SIZE(sdr_tx_on); i++)
			sdr_phy_upd(s, sdr_tx_on[i][0], sdr_tx_on[i][1], sdr_tx_on[i][2] |
				    ((sdr_tx_on[i][0] & ~0x10000) == SDR_TX_POWER ? s->tx_power << 16 :
				     sdr_tx_on[i][0] == SDR_TX_DC ? sdr_tx_word(s, 0) : 0));
		/* Now and then the PHY switches TX off by itself; the A-die tells (bit 5), and a whole stop and start cures it */
		ret = s->err ? -EIO : !sdr_tx_adie_on(s) ? -EAGAIN : 0;
		if (!ret && s->chip->mt7961 && (!(sdr_mcu_op(s, sdr_tx_on[0][0], 0, 0) & SDR_TX_RXOFF) || !(sdr_mcu_op(s, SDR_TX_TONE, 0, 0) & SDR_TX_GO))) {
			dev_err(s->dev->mt76.dev, "sdr: tx: the receiver is not off, or the tone not on\n");
			ret = -EIO;
		}
		if (!ret)
			break;
		err = sdr_tx_off(s, before);
		if (!err && ret == -EAGAIN && *restarts < 4)
			continue;
		if (!err && ret == -EAGAIN) {
			dev_err(s->dev->mt76.dev, "sdr: tx: the transmitter does not stay on\n");
			ret = -EIO;
		}
		sdr_tx_bus(s, false);
		return err ? err : ret;
	}
	/* the program may be the only one left to switch TX off */
	sdr_play_after(s->dev, ops, sdr_tx_off_ops(before, ops));
	sdr_tx_look = jiffies;
	return 0;
}

static int sdr_tx_burst(struct mt7921_sdr *s, struct mt7921_sdr_tx *t)
{
	u32 before[ARRAY_SIZE(sdr_tx_on) + 1], us;
	int period = sdr_tx_period(s, t->rate), ret, err;

	if (period < 0)
		return period;
	/* faster only as a stream: its thread has real-time priority, this one ran dry after 5 s on a busy PC */
	if (t->rate > 5850000 || !t->count || t->count > 8ULL * t->rate)
		return -EINVAL;
	us = min_t(u64, div_u64((u64)t->count * period, 128 * 256) + 100000, 8000000);
	/* no waiting for the first samples' pages once TX is on; pages that come late after that only end the burst */
	if (fault_in_readable(u64_to_user_ptr(t->samples), min(t->count, sdr_dplay_words) * 4))
		return -EFAULT;
	ret = sdr_tx_begin(s, before, &t->restarts);
	if (ret)
		return ret;
	ret = sdr_play(s, u64_to_user_ptr(t->samples), t->count, period, us, sdr_tx_word(s, 0), false, true);
	t->played = sdr_play_res[0];
	t->elapsed_us = sdr_play_res[1];
	t->end = sdr_play_res[2];
	t->late = sdr_play_res[3];
	t->ring_low = sdr_stat.low;
	err = sdr_tx_off(s, before);
	err = sdr_tx_bus(s, false) ?: err;
	if (!ret && t->end == 2)
		ret = -EINTR;
	return err ? err : ret;
}

/* Transmit stream: write() fills sdr_txs.fifo, the thread below keeps the card's ring filled from it, with silence where nothing
 * was written. If the thread or the PC stops, the ring runs empty and the program switches the transmitter off by itself. */
#define SDR_TXS_FIFO	SZ_256K		/* samples, a power of two */
/* How far the ring is filled: the whole ring at 5 MS/s and above (MT7921: from 2.6), less below for a short delay. A held-up thread has at least what is left of
 * the fill without a refill and its sending, a sleep and the program's look-ahead of 4112 words: about 2.1 ms at 7.5 MS/s, 3.3 at 5; on the MT7921 2.4 at 5.83, 2.7 at 5.
 * With less than a refill waiting, the writer has until the ring is down by three of them before silence fills it up; then the thread has two less. */
static u32 sdr_txs_fill(u32 rate)
{
	return min_t(u32, roundup(12304 + rate / 1000 * 12 / 5, SDR_DPLAY_CHUNK), sdr_dplay_words);
}
#define SDR_TXS_IDLE	(10 * HZ)	/* nothing written for this long: the sender hangs, or a child of a killed one holds the file */
static struct {
	struct mt7921_sdr_tx_result res;	/* the thread fills it in */
	u32 buf[SDR_DPLAY_CHUNK];
	u64 head, tail;			/* samples written, and sent to the card; only the thread moves the tail */
	u32 period;
	u32 fill;			/* words, sdr_txs_fill() */
	u32 stop;			/* 1 send what was written, 2 at once */
	bool on;			/* until the program is done, or lost */
	struct cpumask cpus;		/* where the caller of TX_START may run */
	u32 before[ARRAY_SIZE(sdr_tx_on) + 1];
} sdr_txs;
static u32 *sdr_txs_fifo;
static u32 sdr_txs_count;		/* streams started: a write() belongs to one */
static DECLARE_WAIT_QUEUE_HEAD(sdr_txs_wq);

/* How many words the program has played. It reports only every 4096 (REP), but keeps exact time, so the clock tells how far it is in between. A report is
 * always seen late: the earliest of the last 64 to 128, against the program's own pace, tells best when a block began, and it can only be too late. So the
 * result is not too high, as long as the clocks differ by less than about 240 ppm: SDR_TXS_SLACK over 128 blocks. The PC's must not be adjusted (raw).
 * If it were too high, words not yet played would be overwritten, and the sum at the end of the stream would be wrong. */
#define SDR_TXS_SLACK	128		/* words */
struct sdr_txs_pos {
	bool begun;			/* the first block is out */
	u32 rep;
	u64 blocks;			/* reported so far */
	s64 now64, last64;		/* ns: the earliest beginning of block 0 by these 64 reports, and by the 64 before */
};

static u32 sdr_txs_played(struct sdr_txs_pos *p, u32 rep)
{
	s64 block = (s64)sdr_txs.period * 125;		/* ns for 4096 words; the period is in 1/256 of 1/128 us */
	s64 now = ktime_get_raw_ns(), ahead;
	u32 new = (rep - p->rep) / 4096;

	if (new) {
		if (!p->begun)
			p->now64 = p->last64 = S64_MAX;
		p->begun = true;
		if ((p->blocks + new) / 64 != p->blocks / 64) {
			p->last64 = p->now64;
			p->now64 = S64_MAX;
		}
		p->blocks += new;
		p->rep = rep;
		p->now64 = min_t(s64, p->now64, now - (s64)p->blocks * block);
	}
	if (!p->begun)
		return rep;
	ahead = div64_s64((now - min(p->now64, p->last64) - (s64)p->blocks * block) * 4096, block) - SDR_TXS_SLACK;
	return rep + clamp_t(s64, ahead, 0, 4096);
}

static int sdr_txs_thread(void *arg)
{
	struct mt7921_sdr *s = arg;
	struct mt792x_dev *dev = s->dev;
	struct mt7921_sdr_tx_result *r = &sdr_txs.res;
	const u32 mb = SDR_MAILBOX + SDR_MB_DAC, null = sdr_tx_word(s, 0);
	u32 sum = sdr_dplay_words * null, quiet = 0, end = 0, stop, level, n, i, pos, tag, w;
	u64 fed = sdr_dplay_words, tail = 0;
	unsigned long limit = jiffies + 2 * HZ, idle = jiffies + SDR_TXS_IDLE;	/* (a ring lasts 0.5 s at most) */
	bool pause = false;
	struct sdr_txs_pos at = {};

	/* taskset on the sender keeps this off a CPU with busy interrupts. Here, as a new kernel thread resets what was set before */
	set_cpus_allowed_ptr(current, &sdr_txs.cpus);
	while (!sdr_dplay_done(dev, s->done0)) {
		if (time_after(jiffies, limit)) {
			dev_err(dev->mt76.dev, "sdr: tx stream not done (phase %#x): TX may be on until sdr-down\n",
				mt76_rr(dev, SDR_MAILBOX + SDR_MB_PHASE));
			WRITE_ONCE(s->dead, true);
			break;
		}
		level = (u32)fed - sdr_txs_played(&at, mt76_rr(dev, mb + 48));
		stop = smp_load_acquire(&sdr_txs.stop);	/* before the head, which stays where it is after that */
		n = min_t(u64, smp_load_acquire(&sdr_txs.head) - tail, sdr_dplay_arm);
		if (n)
			idle = jiffies + SDR_TXS_IDLE;
		if (!end)
			end = stop == 2 ? 2 : time_after(jiffies, idle) ? 6 : sdr_tx_lost(s) ? 7 : 0;
		if (!end)
			sdr_stat_note(level, true);
		if (end || level > sdr_txs.fill - sdr_dplay_arm ||
		    (n < sdr_dplay_arm && level > sdr_txs.fill - 3 * sdr_dplay_arm && !stop)) {
			usleep_range(50, 100);		/* END set: feeding is over, the ring runs empty */
			continue;
		}
		if (!n && stop && quiet++ == 3 * SDR_DPLAY_CHUNK / sdr_dplay_arm) {	/* 6144 samples of silence: the program stops up to 4112 early */
			end = 1;
			continue;
		}
		tag = div_u64_rem(fed, sdr_dplay_words, &pos) & 1 ? SDR_DPLAY_TAG : 0;
		for (i = 0; i < sdr_dplay_arm; i++) {
			w = i < n ? sdr_tx_word(s, sdr_txs_fifo[(tail + i) % SDR_TXS_FIFO]) : null;
			sum += w;
			sdr_txs.buf[i] = w | tag;
		}
		if (sdr_pda_send(dev, SDR_DPLAY_RING + 4 * pos, sdr_txs.buf, sdr_dplay_arm * 4,
				 /* the ring is low, not just the writer slow: as fast as the card can */
				 level < sdr_txs.fill - 3 * sdr_dplay_arm - 1024 ? min_t(u32, sdr_txs.period, SDR_DPLAY_FAST_PERIOD) : sdr_txs.period)) {
			end = 2;
			continue;
		}
		limit = jiffies + 2 * HZ;
		fed += sdr_dplay_arm;
		if (n && pause && tail)
			r->gaps++;
		pause = n < sdr_dplay_arm;
		tail += n;
		smp_store_release(&sdr_txs.tail, tail);
		wake_up_interruptible(&sdr_txs_wq);
	}
	r->samples = tail;
	r->end = mt76_rr(dev, mb + 40);
	if (r->end == 4 && end)			/* the ring ran empty on purpose */
		r->end = end;
	r->late = mt76_rr(dev, mb + 60);
	r->ring_low = r->end == 4 ? 0 : sdr_stat.low;
	/* what was left in the ring is silence, if the end came as planned */
	if (r->end == 1 && mt76_rr(dev, mb + 76) != sum - ((u32)fed - mt76_rr(dev, mb + 32)) * null)
		dev_err(dev->mt76.dev, "sdr: tx stream: the card did not play what it was sent\n");
	/* Now, not at TX_STOP, which may never come. Nobody else sends commands while ON is set. */
	if (!READ_ONCE(s->dead))
		sdr_tx_bus(s, false);
	smp_store_release(&sdr_txs.on, false);
	wake_up(&sdr_txs_wq);
	return 0;
}

static int sdr_txs_start(struct mt7921_sdr *s, u32 rate)
{
	struct mt792x_dev *dev = s->dev;
	int period = sdr_tx_period(s, rate), ret = 0, i;
	struct task_struct *t;
	u32 restarts = 0;

	if (period < 0)
		return period;
	t = kthread_create(sdr_txs_thread, s, "sdr_tx");
	if (IS_ERR(t))
		return PTR_ERR(t);
	memset(&sdr_txs, 0, sizeof(sdr_txs));
	sdr_txs.period = period;
	sdr_txs.fill = sdr_txs_fill(rate);
	cpumask_copy(&sdr_txs.cpus, current->cpus_ptr);
	/* a ring of silence first: 5 ms at 5 MS/s before the first sample */
	for (i = 0; i < SDR_DPLAY_CHUNK; i++)
		sdr_txs.buf[i] = sdr_tx_word(s, 0);
	for (i = 0; !ret && i < sdr_dplay_words; i += SDR_DPLAY_CHUNK)
		ret = sdr_pda_send(dev, SDR_DPLAY_RING + 4 * i, sdr_txs.buf, SDR_DPLAY_CHUNK * 4, 0);
	if (!ret)
		ret = sdr_tx_begin(s, sdr_txs.before, &restarts);
	if (ret) {
		kthread_stop(t);		/* it has not run */
		return ret;
	}
	/* 50 ms is never reached: the program gives up once a block ends 32.8 ms late */
	sdr_play_setup(s, period, 0, 50000, sdr_tx_word(s, 0), SDR_DPLAY_TAG);
	s->done0 = mt76_rr(dev, SDR_MAILBOX + SDR_MB_DONE);
	sdr_txs_count++;
	sdr_txs.on = true;
	sdr_txs_task = get_task_struct(t);
	/* Too late, see sdr_txs_fill, and the stream ends. It still has to leave some of its CPU: see sdr_dplay_pace */
	sched_set_fifo(t);
	sdr_dplay_go(dev);
	wake_up_process(t);
	dev_info(dev->mt76.dev, "sdr: tx stream started, %u samples/s%s, %u restarts\n", rate, sdr_tx_dry ? ", dry" : "", restarts);
	return 0;
}

/* DRAIN: send what was written first. Otherwise, or on a signal, the stream ends within the card's ring. The results are in
 * sdr_txs.res, except after -EPIPE: no stream. With the lock held. */
static int sdr_txs_stop(struct mt7921_sdr *s, bool drain)
{
	struct mt7921_sdr_tx_result *r = &sdr_txs.res;
	int ret = 0, err;

	if (!sdr_txs_task)
		return -EPIPE;
	smp_store_release(&sdr_txs.stop, drain ? 1 : 2);
	if (drain && wait_event_interruptible(sdr_txs_wq, !smp_load_acquire(&sdr_txs.on))) {
		WRITE_ONCE(sdr_txs.stop, 2);
		ret = -EINTR;
	}
	/* not kthread_stop() alone: a thread that has not run yet would never wait for the program */
	wait_event(sdr_txs_wq, !smp_load_acquire(&sdr_txs.on));
	kthread_stop_put(sdr_txs_task);
	sdr_txs_task = NULL;
	err = sdr_tx_off(s, sdr_txs.before);
	err = sdr_tx_bus(s, false) ?: err;
	dev_info(s->dev->mt76.dev, "sdr: tx stream stopped (end %u): %llu samples, %u gaps, %u late, ring low %u\n",
		 r->end, r->samples, r->gaps, r->late, r->ring_low);
	return err ? err : ret;
}

/* n more samples fit, and no more than tx_ahead wait */
static bool sdr_txs_room(struct mt7921_sdr *s, u32 n)
{
	return (u32)(READ_ONCE(sdr_txs.head) - smp_load_acquire(&sdr_txs.tail)) <= min(READ_ONCE(s->tx_ahead), SDR_TXS_FIFO - n);
}

static ssize_t sdr_fwrite(struct file *f, const char __user *ub, size_t count, loff_t *ppos)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	u32 n, off, first, stream = READ_ONCE(sdr_txs_count);
	size_t done = 0;
	int ret = 0;

	if (!count || count % 4)
		return -EINVAL;
	while (!ret && done < count) {
		n = min_t(size_t, (count - done) / 4, SDR_TXS_FIFO / 2);	/* a packet whole, a longer signal in pieces */
		ret = wait_event_interruptible(sdr_txs_wq, !READ_ONCE(sdr_txs.on) || sdr_txs_room(s, n));
		if (ret)
			break;
		mutex_lock(&s->lock);		/* against TX_STOP and other writers */
		if (!READ_ONCE(sdr_txs.on) || sdr_txs_count != stream) {
			ret = -EPIPE;
		} else if (sdr_txs_room(s, n)) {	/* else another writer was faster */
			off = sdr_txs.head % SDR_TXS_FIFO;
			first = min(n, SDR_TXS_FIFO - off);
			if (copy_from_user(sdr_txs_fifo + off, ub + done, first * 4) ||
			    copy_from_user(sdr_txs_fifo, ub + done + first * 4, (n - first) * 4)) {
				ret = -EFAULT;
			} else {
				smp_store_release(&sdr_txs.head, sdr_txs.head + n);
				done += n * 4;
			}
		}
		mutex_unlock(&s->lock);
	}
	return done ? done : ret;
}

static int sdr_stream_start(struct mt7921_sdr *s, u32 rate, u64 hz)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, wr;
	s64 wait;
	int ret = 0;

	if (s->streaming)
		return -EBUSY;
	if (s->dead)
		return -EIO;
	if (!hz || hz != s->hz)		/* 0: the last tune failed */
		ret = sdr_rf_tune(s, hz);
	if (!ret)			/* after the tune: a band's table resets the analog filter to 20 MHz */
		ret = sdr_rf_rate(s, rate);
	if (ret)
		return ret;
	/* The RST_CTRL pulse after a burst wakes the MAC receiver: up to 0.24 s of wrong level and zero runs (results.txt 113). It can't
	 * stay off instead: no samples then (112). */
	wait = s->tx_end ? 300 - ktime_ms_delta(ktime_get(), s->tx_end) : 0;
	if (wait > 0)
		msleep(wait);
	r->next_seq = 0;
	r->packets = r->bad_len = r->bad_nonce = r->seq_gaps = r->dev_gaps = 0;
	r->ring_seq = ~0;		/* the next payload starts a new piece */
	smp_store_release(&r->ring_tail, smp_load_acquire(&r->ring_head));	/* drop what is unread; only NAPI moves the head */
	r->ring_drops = 0;
	mt76_wr(dev, SDR_STOPREG, 0);
	mt76_wr(dev, mb + SDR_MB_LIMIT, 0);	/* until STOP */
	/* Poll guard: past it the program can't prove ICAP didn't lap the DMA; ~half a ring (us at
	 * the word rate, twice the sample rate with both chains). */
	wr = rate * (s->chain == 2 ? 2 : 1);
	mt76_wr(dev, mb + SDR_MB_GUARD, wr == 40 ? 750 : wr == 80 ? 375 : wr == 160 ? 190 : wr == 320 ? 95 : 48);
	s->done0 = mt76_rr(dev, mb + SDR_MB_DONE);
	smp_store_release(&s->streaming, true);
	mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_STREAM);
	dev_info(dev->mt76.dev, "sdr: stream started, %u MSps at %llu Hz\n", rate, hz);
	return 0;
}

static int sdr_stream_stop(struct mt7921_sdr *s)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	struct mt792x_dev *dev = s->dev;
	unsigned long timeout = jiffies + msecs_to_jiffies(3000);
	u32 mb = SDR_MAILBOX, res[8];
	int i;

	if (!s->streaming)
		return 0;
	/* The MCU polls STOPREG between packets; SYSRAM is unreadable until it releases the grant. */
	mt76_wr(dev, SDR_STOPREG, SDR_STOPMAGIC);
	while (mt76_rr(dev, mb + SDR_MB_CANARY) != SDR_CANARY ||
	       mt76_rr(dev, mb + SDR_MB_DONE) != s->done0 + 1) {
		if (time_after(jiffies, timeout)) {
			dev_err(dev->mt76.dev, "sdr: stream did not stop: grant may still be held\n");
			return -EIO;
		}
		msleep(5);
	}
	mt76_wr(dev, SDR_STOPREG, 0);
	smp_store_release(&s->streaming, false);
	wake_up_interruptible(&r->ring_wq);
	for (i = 0; i < 8; i++)
		res[i] = mt76_rr(dev, mb + SDR_MB_RESULT + 4 * i);
	dev_info(dev->mt76.dev,
		 "sdr: stream stopped (state %u): %u packets, %u device gaps, max backlog %u, max poll %u us, DMA err %#x; host %u packets, %u seq gaps, %llu B dropped\n",
		 res[4], res[0], res[1], res[2], res[3], res[5], r->packets, r->seq_gaps,
		 r->ring_drops);
	return 0;
}

static int sdr_fopen(struct inode *inode, struct file *f)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	int ret = 0;

	mutex_lock(&s->lock);
	if (!s->up)
		ret = -ENODEV;
	else if (s->open)
		ret = -EBUSY;		/* one reader: the ring has a single tail */
	else {
		s->open = true;
		s->tx_power = 0;	/* a program that doesn't ask sends at the lowest */
		s->tx_ahead = SDR_TXS_FIFO;
	}
	mutex_unlock(&s->lock);
	return ret;
}

static int sdr_frelease(struct inode *inode, struct file *f)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);

	mutex_lock(&s->lock);
	sdr_txs_stop(s, false);
	sdr_stream_stop(s);
	s->open = false;
	mutex_unlock(&s->lock);
	return 0;
}

/* Blocks until samples arrive; returns 0 once a stopped stream is drained. Never crosses a break. */
static ssize_t sdr_fread(struct file *f, char __user *buf, size_t count, loff_t *ppos)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	u32 tail, avail, off, first, n, k, brk;
	int ret;

again:
	ret = wait_event_interruptible(r->ring_wq,
				       smp_load_acquire(&r->ring_head) != READ_ONCE(r->ring_tail) ||
				       !smp_load_acquire(&s->streaming));
	if (ret)
		return ret;
	mutex_lock(&s->lock);		/* shutdown frees the ring under the same lock */
	tail = r->ring_tail;
	avail = smp_load_acquire(&r->ring_head) - tail;
	n = min_t(u32, avail, count & ~3u);
	if (!s->up) {
		ret = -ENODEV;
	} else if (n) {
		off = tail & (r->ring_size - 1);
		brk = r->ring_brk[off / SDR_EVT_PAYLOAD];
		for (k = SDR_EVT_PAYLOAD - off % SDR_EVT_PAYLOAD; k < n; k += SDR_EVT_PAYLOAD)
			if (r->ring_brk[((tail + k) & (r->ring_size - 1)) / SDR_EVT_PAYLOAD] != brk)
				n = k;
		first = min(n, r->ring_size - off);
		if (copy_to_user(buf, r->ring + off, first) ||
		    copy_to_user(buf + first, r->ring, n - first))
			ret = -EFAULT;
		else {
			r->read_brk = brk;
			smp_store_release(&r->ring_tail, tail + n);
		}
	} else if (!avail && s->streaming) {	/* restarted meanwhile: wait for the new stream */
		mutex_unlock(&s->lock);
		goto again;
	}
	mutex_unlock(&s->lock);
	return ret ? ret : n;
}

/* Readable: samples wait, or read() returns at once because no stream runs. Writable: half the transmit
 * buffer is free, or write() fails at once because no transmit stream runs. */
static __poll_t sdr_fpoll(struct file *f, poll_table *wait)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	__poll_t m = 0;

	poll_wait(f, &r->ring_wq, wait);
	poll_wait(f, &sdr_txs_wq, wait);
	if (smp_load_acquire(&r->ring_head) != r->ring_tail || !smp_load_acquire(&s->streaming))
		m |= EPOLLIN | EPOLLRDNORM;
	if (!READ_ONCE(sdr_txs.on) || sdr_txs_room(s, SDR_TXS_FIFO / 2))
		m |= EPOLLOUT | EPOLLWRNORM;
	return m;
}

static long sdr_fioctl(struct file *f, unsigned int cmd, unsigned long arg)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	void __user *uarg = (void __user *)arg;
	struct mt7921_sdr_start st;
	struct mt7921_sdr_gain g;
	struct mt7921_sdr_info info = {};
	struct mt7921_sdr_tx tx;
	struct mt7921_sdr_tx_null null;
	bool was;
	long ret = 0;
	u64 hz;
	u32 chain, power, rate, ahead;

	mutex_lock(&s->lock);
	if (!s->up) {			/* the card is gone, the file still open */
		mutex_unlock(&s->lock);
		return -ENODEV;
	}
	if (sdr_txs_task && (cmd == MT7921_SDR_START || cmd == MT7921_SDR_TUNE || cmd == MT7921_SDR_GAIN || cmd == MT7921_SDR_CHAIN ||
			     cmd == MT7921_SDR_TX || cmd == MT7921_SDR_TX_START || cmd == MT7921_SDR_TX_NULL)) {
		mutex_unlock(&s->lock);
		return -EBUSY;
	}
	switch (cmd) {
	case MT7921_SDR_START:
		if (copy_from_user(&st, uarg, sizeof(st)))
			ret = -EFAULT;
		else
			ret = sdr_stream_start(s, st.rate_msps, (u64)st.freq_mhz * 1000000);
		break;
	case MT7921_SDR_STOP:
		ret = sdr_stream_stop(s);
		break;
	case MT7921_SDR_TUNE:
		/* A-die only, through the host's bridge: safe while the MCU streams. A band
		 * change also writes a PHY word (an MCU op): stop around it, as for gain. */
		if (copy_from_user(&hz, uarg, sizeof(hz))) {
			ret = -EFAULT;
			break;
		}
		was = s->streaming && sdr_rf_band_of(s, hz) >= 0 && (sdr_rf_band_of(s, hz) != s->band || !s->hz);
		if (was)
			ret = sdr_stream_stop(s);
		if (!ret)
			ret = sdr_rf_tune(s, hz);
		if (was && !ret)
			ret = sdr_stream_start(s, s->rate, s->hz);
		break;
	case MT7921_SDR_GAIN:
		/* PHY words need MCU ops, and the MCU is busy streaming: stop around them */
		if (copy_from_user(&g, uarg, sizeof(g))) {
			ret = -EFAULT;
			break;
		}
		if (g.manual && (g.lna > (s->chip->mt7961 ? 5 : 4) || g.lpf > 9 || g.digital < -32 || g.digital > 31)) {
			ret = -EINVAL;
			break;
		}
		was = s->streaming;
		if (was)
			ret = sdr_stream_stop(s);
		if (!ret)
			ret = sdr_rf_gain(s, &g);
		if (was && !ret)
			ret = sdr_stream_start(s, s->rate, s->hz);
		break;
	case MT7921_SDR_CHAIN:
		if (get_user(chain, (u32 __user *)uarg)) {
			ret = -EFAULT;
			break;
		}
		if (chain > 2 || (chain == 2 && s->streaming && s->rate == 320)) {
			ret = -EINVAL;
			break;
		}
		was = s->streaming;
		if (was)
			ret = sdr_stream_stop(s);
		if (!ret)
			s->chain = chain;	/* the route is written by sdr_rf_rate() at START */
		if (was && !ret)
			ret = sdr_stream_start(s, s->rate, s->hz);
		break;
	case MT7921_SDR_INFO:
		info.packets = r->packets;
		info.bytes = (u64)r->packets * SDR_EVT_PAYLOAD;
		info.drops = r->ring_drops;
		info.seq_gaps = r->seq_gaps;
		info.dev_gaps = r->dev_gaps;
		info.bad_len = r->bad_len;
		info.streaming = s->streaming;
		info.rate_msps = s->rate;
		info.freq_mhz = (u32)DIV_ROUND_CLOSEST_ULL(s->hz, 1000000);
		info.chain = s->chain;
		if (copy_to_user(uarg, &info, sizeof(info)))
			ret = -EFAULT;
		break;
	case MT7921_SDR_TX_GAIN:
		if (get_user(power, (u32 __user *)uarg))
			ret = -EFAULT;
		else if (power > (s->chip->mt7961 ? min_t(u32, sdr_tx_mt7921_power, SDR_TX_POWER_MAX) : SDR_TX_POWER_MAX))
			ret = -EINVAL;
		else
			s->tx_power = power;
		break;
	case MT7921_SDR_TX_NULL:
		if (copy_from_user(&null, uarg, sizeof(null)))
			ret = -EFAULT;
		else if (s->band < 0 || s->band >= ARRAY_SIZE(s->tx_null))
			ret = -ERANGE;
		else if (abs(null.i) > 128 * 64 || abs(null.q) > 128 * 64)
			ret = -EINVAL;
		else
			s->tx_null[s->band] = null;
		break;
	case MT7921_SDR_TX_AHEAD:
		if (get_user(ahead, (u32 __user *)uarg))
			ret = -EFAULT;
		else if (ahead < SDR_DPLAY_CHUNK || ahead > SDR_TXS_FIFO)
			ret = -EINVAL;
		else
			WRITE_ONCE(s->tx_ahead, ahead);
		break;
	case MT7921_SDR_BREAKS:
		ret = put_user(r->read_brk, (u32 __user *)uarg);
		break;
	case MT7921_SDR_TX:
		if (copy_from_user(&tx, uarg, sizeof(tx))) {
			ret = -EFAULT;
			break;
		}
		tx.played = tx.elapsed_us = tx.end = tx.late = tx.ring_low = tx.restarts = 0;
		ret = sdr_tx_burst(s, &tx);
		if (copy_to_user(uarg, &tx, sizeof(tx)))
			ret = -EFAULT;
		break;
	case MT7921_SDR_TX_START:
		ret = get_user(rate, (u32 __user *)uarg) ? -EFAULT : sdr_txs_start(s, rate);
		break;
	case MT7921_SDR_TX_STOP:
		ret = sdr_txs_stop(s, true);
		if (ret != -EPIPE && copy_to_user(uarg, &sdr_txs.res, sizeof(sdr_txs.res)))
			ret = -EFAULT;
		break;
	default:
		ret = -ENOTTY;
	}
	mutex_unlock(&s->lock);
	return ret;
}

static const struct file_operations sdr_fops = {
	.owner = THIS_MODULE,
	.open = sdr_fopen,
	.release = sdr_frelease,
	.read = sdr_fread,
	.write = sdr_fwrite,
	.poll = sdr_fpoll,
	.unlocked_ioctl = sdr_fioctl,
	.llseek = noop_llseek,
};

/* debugfs mt7921_sdr/: register access for experiments, every write logged for undo.
 *   phy: write "ADDR CLEAR SET" (hex) for a read-modify-write through the program ("ADDR 0 0" only
 *        reads); refused while streaming (the program is busy). Read: "ADDR VALUE" after the op.
 *   rf:  write "PORT REG" or "PORT REG VALUE" (hex; A-die bridge, also while streaming). Port 5 (TOP) only reads. */
static struct dentry *sdr_dbg;
static u32 sdr_dbg_addr, sdr_dbg_val;

static ssize_t sdr_dbg_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[32];
	int len = scnprintf(buf, sizeof(buf), "%08x %08x\n", sdr_dbg_addr, sdr_dbg_val);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

static ssize_t sdr_dbg_write(struct file *f, const char __user *ub, size_t n, loff_t *pos,
			     bool phy)
{
	struct mt7921_sdr *s = f->private_data;
	char buf[64] = {};
	u32 a, b, c = 0;
	int k;
	ssize_t ret = n;

	if (n >= sizeof(buf) || copy_from_user(buf, ub, n))
		return -EINVAL;
	k = sscanf(buf, "%x %x %x", &a, &b, &c);
	if (phy ? k != 3 || a & 3 : k < 2 || (a > 1 && (a != 5 || k == 3)) || b > 0xffc || b & 3)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (!s->up || sdr_txs_task || (phy && s->streaming)) {
		ret = -EBUSY;
	} else {
		s->err = 0;
		if (phy) {
			if (b || c)
				sdr_phy_upd(s, a, b, c);
			sdr_dbg_addr = a;
			sdr_dbg_val = sdr_mcu_op(s, a, 0, 0);
		} else {
			if (k == 3)
				sdr_rf_wr(s, a, b, c);
			sdr_dbg_addr = a << 16 | b;
			sdr_dbg_val = sdr_rf_rd(s, a, b);
		}
		if (s->err)
			ret = s->err;
	}
	mutex_unlock(&s->lock);
	return ret;
}

static ssize_t sdr_dbg_phy_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	return sdr_dbg_write(f, ub, n, pos, true);
}

static ssize_t sdr_dbg_rf_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	return sdr_dbg_write(f, ub, n, pos, false);
}

static const struct file_operations sdr_dbg_phy_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_read, .write = sdr_dbg_phy_write,
	.llseek = default_llseek,
};

static const struct file_operations sdr_dbg_rf_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_read, .write = sdr_dbg_rf_write,
	.llseek = default_llseek,
};

/* The card's MAC address, for programs to tell cards apart: there is no Wi-Fi interface to ask in SDR mode. Only passed through. */
static char *sdr_mac = "";
module_param(sdr_mac, charp, 0444);
MODULE_PARM_DESC(sdr_mac, "SDR mode: the card's MAC address, set by tools/sdr-up.sh");

int sdr_service_setup(struct mt7921_sdr *s)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	u8 *ring;
	int ret, i;

	sdr_dplay_words = s->chip->ring;
	sdr_dplay_arm = s->chip->arm;
	init_waitqueue_head(&r->ring_wq);
	ring = vzalloc(SDR_RING_SIZE + SDR_RING_SIZE / SDR_EVT_PAYLOAD * sizeof(u32) + SDR_TXS_FIFO * sizeof(u32));
	if (!ring)
		return -ENOMEM;
	r->ring_size = SDR_RING_SIZE;
	r->ring_brk = (u32 *)(ring + SDR_RING_SIZE);
	sdr_txs_fifo = r->ring_brk + SDR_RING_SIZE / SDR_EVT_PAYLOAD;
	smp_wmb();
	WRITE_ONCE(r->ring, ring);

	s->misc.minor = MISC_DYNAMIC_MINOR;
	s->misc.name = "mt7921_sdr";
	s->misc.fops = &sdr_fops;
	s->misc.mode = 0666;
	ret = misc_register(&s->misc);
	if (ret) {
		WRITE_ONCE(r->ring, NULL);
		vfree(ring);
		return ret;
	}
	/* The receive threads refill the card's event ring. At normal priority and under CPU load they ran late, and the
	 * card's program stood still for 1-2.5 ms and lost samples (most likely on a full ring). Until the module goes. */
	mt76_for_each_q_rx(&s->dev->mt76, i)
		if (s->dev->mt76.napi[i].thread)
			sched_set_fifo(s->dev->mt76.napi[i].thread);
	sdr_svc = s;
	s->up = true;
	sdr_dbg = debugfs_create_dir("mt7921_sdr", NULL);
	debugfs_create_file("phy", 0600, sdr_dbg, s, &sdr_dbg_phy_fops);
	debugfs_create_file("rf", 0600, sdr_dbg, s, &sdr_dbg_rf_fops);
	debugfs_create_u32("dplay_chunk", 0600, sdr_dbg, &sdr_dplay_chunk);
	debugfs_create_u32("dplay_batch", 0600, sdr_dbg, &sdr_dplay_batch);
	debugfs_create_u32("dplay_pace", 0600, sdr_dbg, &sdr_dplay_pace);
	debugfs_create_u32("dplay_rearm", 0600, sdr_dbg, &sdr_dplay_rearm);
	debugfs_create_u32("tx_arm", 0600, sdr_dbg, &sdr_tx_arm);
	debugfs_create_bool("tx_dry", 0600, sdr_dbg, &sdr_tx_dry);
	debugfs_create_file("dplay_stat", 0400, sdr_dbg, NULL, &sdr_stat_fops);
	debugfs_create_file("play", 0600, sdr_dbg, s, &sdr_dbg_play_fops);
	dev_info(s->dev->mt76.dev, "sdr: up: /dev/mt7921_sdr\n");
	return 0;
}

/* From mt7921_pci_remove(), before the host DMA rings go away. */
void mt7921e_sdr_shutdown(struct mt792x_dev *dev)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	struct mt7921_sdr *s = sdr_svc;
	u8 *ring;

	if (!s || !s->up)
		return;
	debugfs_remove_recursive(sdr_dbg);	/* waits for a write in progress; before the lock */
	sdr_dbg = NULL;
	misc_deregister(&s->misc);
	mutex_lock(&s->lock);
	sdr_txs_stop(s, false);
	sdr_stream_stop(s);
	sdr_pda_drain(dev);
	s->up = false;
	smp_store_release(&s->streaming, false);	/* if the stop timed out: a waiting read() must return */
	ring = r->ring;
	WRITE_ONCE(r->ring, NULL);
	msleep(50);		/* let a NAPI pass still copying a late event finish */
	vfree(ring);
	s->dead = false;	/* one more try: the program may have finished since */
	sdr_undo_restore(s);
	mutex_unlock(&s->lock);
	wake_up_interruptible(&r->ring_wq);
	sdr_svc = NULL;
}
