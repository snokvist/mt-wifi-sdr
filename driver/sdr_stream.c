// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 SDR mode: /dev/mt7921_sdr and the stream command. */

#include <linux/debugfs.h>
#include <linux/fs.h>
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
	ktime_t end = ktime_add_ms(ktime_get(), 20);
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
		idx = readl(&q->regs->dma_idx);
		st = mt76_rr(dev, 0x54000808);
		if (idx == q->head && (st & 0xff) == 0x25)
			return 0;
		udelay(1);
	} while (ktime_before(ktime_get(), end));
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
		dev->mt76.queue_ops->tx_cleanup(&dev->mt76, q, false);
		if (ktime_after(ktime_get(), end))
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

/* Host -> data RAM: aim the PDA once and send LEN bytes as messages of PIECE bytes, one every GAP ns (0: back to back).
 * Waits for the last transfer first and for this one after, so on return the words are in place. */
static int sdr_pda_send(struct mt792x_dev *dev, u32 addr, const void *data, u32 len, u32 piece, u32 gap)
{
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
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
	next = ktime_get();
	for (off = 0; off < len; off += n) {
		n = min(len - off, piece);
		while (gap && ktime_before(ktime_get(), next))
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

/* Words per message while DPLAY streams: one slows the program's DC stores (21.6 -> ~34 cycles), so its length sets how
 * far the program falls behind (it can't see it: the stores queue behind it on the bus). Messages are spaced to 1.25 x
 * the play rate. QPSK EVM at 5 MS/s: 16 or 32 words 8.3-9.5 %, 8 words 6.3-6.7 %. debugfs dplay_chunk. */
static u32 sdr_dplay_chunk = 8;
/* blocks of 4096 samples between two re-arms of the TX path by the program; 0: never. debugfs dplay_rearm, back to 0 after each play */
static u32 sdr_dplay_rearm;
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

/* The tone's DC word that gives no carrier, and s16 I/Q (full scale 512 steps) around it, corrected for the modulator's I/Q
 * imbalance: Q' = 0.96 Q + 0.01 I (FINDINGS "TX": image -54 dBc). */
#define SDR_TX_NULL	((-1024 & 0xfff) | (-2 & 0xfff) << 16)
static u32 sdr_tx_word(u32 x)
{
	s32 i = (s16)x, q = (s16)(x >> 16);

	q = (q * 15729 + i * 164 + (1 << 19)) >> 20;
	i = (i + 32) >> 6;
	return ((i - 1024) & 0xfff) | ((q - 2) & 0xfff) << 16;
}

/* Feed DPLAY (program command 8) until it is done: prime the ring, start it, refill as it frees room. LOOP: SRC is exactly
 * one ring and repeats, without any transfer while it plays. IQ: SRC is s16 I/Q, else ready DC words. Called with the lock held
 * and the mailbox set up. */
static int sdr_dplay(struct mt7921_sdr *s, const u32 __user *src, u32 count, u32 period, u32 maxus, u32 null, u32 *buf, bool loop, bool iq)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, wr = 0, done = mt76_rr(dev, mb + SDR_MB_DONE), k;
	u32 chunk = round_down(clamp_t(u32, sdr_dplay_chunk, 8, SDR_DPLAY_CHUNK), 8);
	/* ns per message: chunk samples x period (1/256 cycle of 7.8125 ns) / 1.25 */
	u32 gap = div_u64((u64)chunk * period * 25, 1024);
	bool started = false, stopped = false;
	u32 pad, i, level;
	unsigned long limit = msecs_to_jiffies(maxus / 1000 + 1000), end = jiffies + limit;
	int err, ret = 0;

	for (;;) {
		if (started && mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 &&
		    mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY) {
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
		if (started && !stopped && (ret || signal_pending(current))) {
			/* feeding stops, so the program runs out within a ring; a repeated ring gets the wrong tag */
			for (k = 0; loop && k < SDR_DPLAY_CHUNK; k++)
				buf[k] = SDR_DPLAY_TAG | null;
			if (loop)
				sdr_pda_send(dev, SDR_DPLAY_RING, buf, SDR_DPLAY_CHUNK * 4, SDR_DPLAY_CHUNK * 4, 0);
			stopped = true;
		}
		k = min_t(u32, count - wr, SDR_DPLAY_CHUNK);
		pad = round_up(k, 32);	/* the PDA never finishes a 4-byte transfer; 128-byte units are tested */
		level = wr - mt76_rr(dev, mb + SDR_MB_DAC + 48);
		if (started)
			sdr_stat_note(level, k);
		if (!stopped && k && level + pad <= SDR_DPLAY_WORDS) {
			memset(buf + k, 0, (pad - k) * 4);
			err = copy_from_user(buf, src + wr, k * 4) ? -EFAULT : 0;
			for (i = 0; iq && i < k; i++)
				buf[i] = sdr_tx_word(buf[i]);
			for (i = 0; i < pad; i++)
				buf[i] = (buf[i] & ~SDR_DPLAY_TAG) | (wr / SDR_DPLAY_WORDS % 2 ? SDR_DPLAY_TAG : 0);
			if (!err)
				err = sdr_pda_send(dev, SDR_DPLAY_RING + 4 * (wr % SDR_DPLAY_WORDS), buf, pad * 4,
						   started ? chunk * 4 : pad * 4, started ? gap : 0);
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
			mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_DPLAY);
			started = true;
			end = jiffies + limit;
			memset(&sdr_stat, 0, sizeof(sdr_stat));
			sdr_stat.low = SDR_DPLAY_WORDS;
			sdr_stat.t0 = sdr_stat.last = ktime_get();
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
/* 5.85 MS/s: a DC store takes 21.6 cycles. 50 kS/s: the program looks at its deadline once per 4096 samples */
#define SDR_DPLAY_MIN_PERIOD	5600
#define SDR_DPLAY_MAX_PERIOD	(128 * 256 * 20)

static ssize_t sdr_dbg_play_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[80];
	int len = scnprintf(buf, sizeof(buf), "%u %u %u %u %u %u\n", sdr_play_res[0], sdr_play_res[1], sdr_play_res[2],
			    sdr_play_res[3], sdr_play_res[4], sdr_play_res[5]);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

/* Set DPLAY's mailbox up, play, and collect the results in sdr_play_res. With the lock held. */
static int sdr_play(struct mt7921_sdr *s, const void __user *src, u32 count, u32 period, u32 maxus, u32 null, bool loop, bool iq)
{
	static const u8 res[] = { 32, 36, 40, 60, 64, 76 };
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX + SDR_MB_DAC, *buf;
	int i, ret;

	if (!s->up || s->streaming || s->dead)
		return s->dead ? -EIO : -EBUSY;
	buf = kmalloc(SDR_DPLAY_CHUNK * 4, GFP_KERNEL);
	if (!buf)
		return -ENOMEM;
	for (i = 0; i < ARRAY_SIZE(res); i++)
		mt76_wr(dev, mb + res[i], 0);
	mt76_wr(dev, mb + 0, sdr_dplay_rearm);
	mt76_wr(dev, mb + 8, null & 0xfff);
	mt76_wr(dev, mb + 12, (null >> 16) & 0xfff);
	mt76_wr(dev, mb + 16, period);
	mt76_wr(dev, mb + 20, loop ? (u32)div_u64((u64)(maxus - 100000) * 128 * 256, period) : count);
	mt76_wr(dev, mb + 24, maxus);
	mt76_wr(dev, mb + 44, loop ? 0 : SDR_DPLAY_TAG);
	mt76_wr(dev, mb + 48, 0);
	ret = sdr_dplay(s, src, count, period, maxus, null & 0x0fff0fff, buf, loop, iq);
	sdr_dplay_rearm = 0;	/* set it before each play: a tone-off run must leave TX_ARM alone */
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
	    !hdr[2] || hdr[2] > 8000000 || (loop && (count != SDR_DPLAY_WORDS || hdr[2] <= 100000)))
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
#define SDR_TX_POWER	0x8300c508	/* chain 1: + 0x10000 */
#define SDR_TX_POWER_MAX	80		/* the highest one tested */
#define SDR_TX_GO	BIT(30)
static const u32 sdr_tx_on[][3] = {
	{ 0x820e3000, 0, SDR_TX_RXOFF },	/* MAC receiver off: when it wakes up, as after every RST_CTRL pulse, it takes the radio from TX */
	{ 0x8300c000, ~0u, 0x00274027 }, { 0x8301c000, ~0u, 0x00274027 },
	{ 0x830ad4d0, ~0u, 0x111f1f01 }, { 0x830ad4d8, ~0u, 0x111f1f00 },
	{ SDR_TX_POWER, 0x00ff0000, 0x80008000 }, { SDR_TX_POWER + 0x10000, 0x00ff0000, 0x80008000 },	/* [23:16]: s->tx_power */
	{ 0x8308fc08, ~0u, SDR_TX_NULL },
	{ 0x8308fc0c, ~0u, 0x00010122 },
	{ SDR_TX_TONE, ~0u, 0x80830000 },						/* on, not yet GO */
	{ 0x8300d008, 0xffff, 0x1dd0 }, { 0x8301d008, 0xffff, 0x1d90 },
	{ 0x83080004, ~0u, 0x00ffffff }, { 0x83080008, ~0u, 0x00ffffff },
	{ 0x83090004, ~0u, 0x00ffffff }, { 0x83090008, ~0u, 0x00ffffff },
	{ 0x8308fc20, ~0u, 1 }, { 0x8309fc20, ~0u, 1 },
	{ 0x8308fc0c, 0, 1 }, { 0x8308fc0c, 1, 0 },					/* load pulse */
	{ SDR_TX_TONE, 0, SDR_TX_GO },
};
#define SDR_TX_HZ	5805000000ULL
#define SDR_TX_RST	0x83080014	/* RST_CTRL: without this pulse a weak carrier stays on */

static bool sdr_tx;
module_param(sdr_tx, bool, 0444);
MODULE_PARM_DESC(sdr_tx, "SDR mode: allow MT7921_SDR_TX (5805 MHz, at most 8 s; owner-approved tests only)");

/* Everything is tried, whatever fails: BEFORE[i] belongs to sdr_tx_on[i], the last one to RST_CTRL. */
static int sdr_tx_off(struct mt7921_sdr *s, const u32 *before)
{
	int i, j, bad = 0;

	for (i = ARRAY_SIZE(sdr_tx_on) - 1; i >= 0; i--) {
		for (j = 0; j < i && sdr_tx_on[j][0] != sdr_tx_on[i][0]; j++)
			;
		if (j < i)		/* listed before: written back there, once */
			continue;
		s->err = 0;
		if (sdr_mcu_op(s, sdr_tx_on[i][0], ~0u, before[i]) != before[i] || s->err)
			bad++;
	}
	s->err = 0;
	sdr_mcu_op(s, SDR_TX_RST, ~0u, 0x00038048);
	s->err = 0;
	if (sdr_mcu_op(s, SDR_TX_RST, ~0u, before[ARRAY_SIZE(sdr_tx_on)]) != before[ARRAY_SIZE(sdr_tx_on)] || s->err)
		bad++;
	s->tx_end = ktime_get();
	if (bad)
		dev_err(s->dev->mt76.dev, "sdr: tx: %d registers not back: TX may be on until sdr-down\n", bad);
	return bad ? -EIO : 0;
}

static int sdr_tx_burst(struct mt7921_sdr *s, struct mt7921_sdr_tx *t)
{
	u32 before[ARRAY_SIZE(sdr_tx_on) + 1], period, us;
	int i, ret, err;

	if (!sdr_tx)
		return -EPERM;
	if (s->hz != SDR_TX_HZ)
		return -ERANGE;
	if (!t->count || t->rate < 50000 || t->rate > 5850000 || t->count > 8ULL * t->rate)
		return -EINVAL;
	if (s->streaming || s->dead)
		return s->dead ? -EIO : -EBUSY;
	period = (u32)DIV_ROUND_CLOSEST_ULL(128000000ULL * 256, t->rate);
	period = max_t(u32, period, SDR_DPLAY_MIN_PERIOD);
	us = min_t(u64, div_u64((u64)t->count * period, 128 * 256) + 100000, 8000000);
	/* no waiting for the first samples' pages once TX is on; pages that come late after that only end the burst */
	if (fault_in_readable(u64_to_user_ptr(t->samples), min(t->count, SDR_DPLAY_WORDS) * 4))
		return -EFAULT;
	s->err = 0;
	for (i = 0; i < ARRAY_SIZE(sdr_tx_on); i++)
		before[i] = sdr_mcu_op(s, sdr_tx_on[i][0], 0, 0);
	before[i] = sdr_mcu_op(s, SDR_TX_RST, 0, 0);
	if (s->err)
		return -EIO;
	/* Left over from something that failed or was killed: "before" would switch it on again at the end */
	if (before[0] & SDR_TX_RXOFF || sdr_mcu_op(s, SDR_TX_TONE, 0, 0) & SDR_TX_GO || s->err) {
		dev_err(s->dev->mt76.dev, "sdr: tx: not in the idle state, no burst: run sdr-down\n");
		return s->err ? -EIO : -EBUSY;
	}
	for (t->restarts = 0; ; t->restarts++) {
		for (i = 0; i < ARRAY_SIZE(sdr_tx_on); i++)
			sdr_phy_upd(s, sdr_tx_on[i][0], sdr_tx_on[i][1], sdr_tx_on[i][2] |
				    ((sdr_tx_on[i][0] & ~0x10000) == SDR_TX_POWER ? s->tx_power << 16 : 0));
		/* Now and then the PHY switches TX off by itself; the A-die tells (bit 5), and a whole stop and start cures it */
		ret = s->err ? -EIO : !(sdr_rf_rd(s, 1, 0x1a4) & BIT(5)) ? -EAGAIN : 0;
		if (ret != -EAGAIN || t->restarts == 4)
			break;
		err = sdr_tx_off(s, before);
		if (err)
			return err;
	}
	if (!ret) {
		/* every 1/8 s: only a safety net since the receiver is off (results.txt 106) */
		sdr_dplay_rearm = max(t->rate / 8 / 4096, 1U);
		ret = sdr_play(s, u64_to_user_ptr(t->samples), t->count, period, us, SDR_TX_NULL, false, true);
		t->played = sdr_play_res[0];
		t->elapsed_us = sdr_play_res[1];
		t->end = sdr_play_res[2];
		t->late = sdr_play_res[3];
		t->ring_low = sdr_stat.low;
	} else if (ret == -EAGAIN) {
		dev_err(s->dev->mt76.dev, "sdr: tx: the transmitter does not stay on\n");
		ret = -EIO;
	}
	err = sdr_tx_off(s, before);
	if (!ret && t->end == 2)
		ret = -EINTR;
	return err ? err : ret;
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
	}
	mutex_unlock(&s->lock);
	return ret;
}

static int sdr_frelease(struct inode *inode, struct file *f)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);

	mutex_lock(&s->lock);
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

/* Readable: samples wait, or read() returns at once because no stream runs. */
static __poll_t sdr_fpoll(struct file *f, poll_table *wait)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;

	poll_wait(f, &r->ring_wq, wait);
	return smp_load_acquire(&r->ring_head) != r->ring_tail || !smp_load_acquire(&s->streaming) ?
	       EPOLLIN | EPOLLRDNORM : 0;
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
	bool was;
	long ret = 0;
	u64 hz;
	u32 chain, power;

	mutex_lock(&s->lock);
	if (!s->up) {			/* the card is gone, the file still open */
		mutex_unlock(&s->lock);
		return -ENODEV;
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
		was = s->streaming && sdr_rf_band_of(hz) >= 0 && (sdr_rf_band_of(hz) != s->band || !s->hz);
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
		if (g.manual && (g.lna > 4 || g.lpf > 9 || g.digital < -32 || g.digital > 31)) {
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
		else if (power > SDR_TX_POWER_MAX)
			ret = -EINVAL;
		else
			s->tx_power = power;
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
	.poll = sdr_fpoll,
	.unlocked_ioctl = sdr_fioctl,
	.llseek = noop_llseek,
};

/* debugfs mt7921_sdr/: register access for experiments, every write logged for undo.
 *   phy: write "ADDR CLEAR SET" (hex) for a read-modify-write through the program ("ADDR 0 0" only
 *        reads); refused while streaming (the program is busy). Read: "ADDR VALUE" after the op.
 *   rf:  write "PORT REG" or "PORT REG VALUE" (hex; A-die bridge, also while streaming). */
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
	if (phy ? k != 3 || a & 3 : k < 2 || a > 1 || b > 0xffc || b & 3)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (!s->up || (phy && s->streaming)) {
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

	init_waitqueue_head(&r->ring_wq);
	ring = vzalloc(SDR_RING_SIZE + SDR_RING_SIZE / SDR_EVT_PAYLOAD * sizeof(u32));
	if (!ring)
		return -ENOMEM;
	r->ring_size = SDR_RING_SIZE;
	r->ring_brk = (u32 *)(ring + SDR_RING_SIZE);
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
	debugfs_create_u32("dplay_rearm", 0600, sdr_dbg, &sdr_dplay_rearm);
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
