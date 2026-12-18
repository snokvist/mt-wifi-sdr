// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 SDR mode: /dev/mt7921_sdr and the stream command. */

#include <linux/debugfs.h>
#include <linux/fs.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include "sdr_internal.h"
#include "sdr_fw.h"
#include "../dma.h"

static struct mt7921_sdr *sdr_svc;	/* for mt7921e_sdr_shutdown(); one device at a time */

static int sdr_stream_start(struct mt7921_sdr *s, u32 rate, u64 hz)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, wr;
	int ret;

	if (s->streaming)
		return -EBUSY;
	ret = sdr_rf_rate(s, rate);
	if (!ret && hz != s->hz)
		ret = sdr_rf_tune(s, hz);
	if (ret)
		return ret;
	r->next_seq = 0;
	r->packets = r->bad_len = r->bad_nonce = r->seq_gaps = r->dev_gaps = 0;
	r->ring_head = r->ring_tail = 0;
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
	else
		s->open = true;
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

/* Blocks until samples arrive; returns 0 once a stopped stream is drained. */
static ssize_t sdr_fread(struct file *f, char __user *buf, size_t count, loff_t *ppos)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	u32 tail = r->ring_tail, avail, off, first, n;
	int ret;

	ret = wait_event_interruptible(r->ring_wq, smp_load_acquire(&r->ring_head) != tail ||
				       !smp_load_acquire(&s->streaming));
	if (ret)
		return ret;
	mutex_lock(&s->lock);		/* shutdown frees the ring under the same lock */
	avail = smp_load_acquire(&r->ring_head) - tail;
	n = min_t(u32, avail, count & ~3u);
	if (!s->up) {
		ret = -ENODEV;
	} else if (n) {
		off = tail & (r->ring_size - 1);
		first = min(n, r->ring_size - off);
		if (copy_to_user(buf, r->ring + off, first) ||
		    copy_to_user(buf + first, r->ring, n - first))
			ret = -EFAULT;
		else
			smp_store_release(&r->ring_tail, tail + n);
	}
	mutex_unlock(&s->lock);
	return ret ? ret : n;
}

static long sdr_fioctl(struct file *f, unsigned int cmd, unsigned long arg)
{
	struct mt7921_sdr *s = container_of(f->private_data, struct mt7921_sdr, misc);
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	void __user *uarg = (void __user *)arg;
	struct mt7921_sdr_start st;
	struct mt7921_sdr_gain g;
	struct mt7921_sdr_info info = {};
	bool was;
	long ret = 0;
	u64 hz;
	u32 chain;

	mutex_lock(&s->lock);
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
		was = s->streaming && sdr_rf_band_of(hz) >= 0 && sdr_rf_band_of(hz) != s->band;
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
		if (chain > 2 || (chain == 2 && s->rate == 320)) {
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

/* dac: the program's command 3 (firmware/sdr_fw.S): after the host has started the TX tone (debugfs phy),
 * write "STEP AMP I0 Q0 PERIOD COUNT MAXUS" (decimal): null + AMP * exp(j phase) into the tone's DC word,
 * phase += STEP (2^32 = one turn) per sample, PERIOD in 1/256 us (0 = free-running), at most COUNT samples
 * and MAXUS us (the program caps it at 8 s). Blocks until the program is done; a signal sets the program's
 * stop word. Whatever ends it, the program then turns TX off itself (null word, tone off, RST_CTRL pulse).
 * Read: "played elapsed end resyncs late16 worst sum" (end 1 count, 2 stop, 3 deadline, 4 underrun, 5 no cycle
 * counter; elapsed in us, resyncs: 16+ us late; with PLYC late16: samples 16+ cycles late, worst in 1/256 cycle). */
static u32 sdr_dac_res[7];
#define SDR_DAC_MAX_PERIOD	(256 * 1000)	/* 1 ms: the program checks stop and deadline every 64 samples */

static ssize_t sdr_dbg_dac_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[96];
	int len = scnprintf(buf, sizeof(buf), "%u %u %u %u %u %u %u\n", sdr_dac_res[0], sdr_dac_res[1], sdr_dac_res[2],
			    sdr_dac_res[3], sdr_dac_res[4], sdr_dac_res[5], sdr_dac_res[6]);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

static ssize_t sdr_dbg_dac_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, step, period, count, maxus, done;
	int amp, i0, q0, i;
	unsigned long end;
	bool stopped = false;
	char buf[96] = {};
	ssize_t ret = n;

	if (n >= sizeof(buf) || copy_from_user(buf, ub, n))
		return -EINVAL;
	if (sscanf(buf, "%u %d %d %d %u %u %u", &step, &amp, &i0, &q0, &period, &count, &maxus) != 7 ||
	    amp < 0 || abs(i0) + amp > 2047 || abs(q0) + amp > 2047 || !count || !maxus || maxus > 8000000 ||
	    period > SDR_DAC_MAX_PERIOD)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (!s->up || s->streaming) {
		mutex_unlock(&s->lock);
		return -EBUSY;
	}
	s->err = 0;
	memset(sdr_dac_res, 0, sizeof(sdr_dac_res));
	mt76_wr(dev, mb + SDR_MB_DAC + 0, step);
	mt76_wr(dev, mb + SDR_MB_DAC + 4, amp);
	mt76_wr(dev, mb + SDR_MB_DAC + 8, i0);
	mt76_wr(dev, mb + SDR_MB_DAC + 12, q0);
	mt76_wr(dev, mb + SDR_MB_DAC + 16, period);
	mt76_wr(dev, mb + SDR_MB_DAC + 20, count);
	mt76_wr(dev, mb + SDR_MB_DAC + 24, maxus);
	mt76_wr(dev, mb + SDR_MB_DAC + 28, 0);
	for (i = 0; i < 3; i++)
		mt76_wr(dev, mb + SDR_MB_DAC + 32 + 4 * i, 0);
	mt76_wr(dev, mb + SDR_MB_DAC + 56, 0);
	mt76_wr(dev, mb + SDR_MB_DAC + 72, 0);
	done = mt76_rr(dev, mb + SDR_MB_DONE);
	mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_DAC);
	end = jiffies + msecs_to_jiffies(maxus / 1000 + 1000);
	for (;;) {
		if (mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 &&
		    mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY)
			break;
		if (!stopped && signal_pending(current)) {
			mt76_wr(dev, mb + SDR_MB_DAC + 28, 1);
			stopped = true;
		}
		if (time_after(jiffies, end)) {
			mt76_wr(dev, mb + SDR_MB_DAC + 28, 1);
			dev_err(dev->mt76.dev, "sdr: dac command not done (phase %#x): stop set, TX may be on until sdr-down\n",
				mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
			ret = -EIO;
			break;
		}
		usleep_range(500, 1000);
	}
	for (i = 0; i < 3; i++)
		sdr_dac_res[i] = mt76_rr(dev, mb + SDR_MB_DAC + 32 + 4 * i);
	sdr_dac_res[3] = mt76_rr(dev, mb + SDR_MB_DAC + 52);
	sdr_dac_res[4] = mt76_rr(dev, mb + SDR_MB_DAC + 60);
	sdr_dac_res[5] = mt76_rr(dev, mb + SDR_MB_DAC + 64);
	mutex_unlock(&s->lock);
	return ret;
}

/* How close the last DPLAY came to running dry, and which step of feeding it took longest (debugfs dplay_stat) */
enum { ST_CHECK, ST_COPY, ST_IDLE0, ST_ARM, ST_QUEUE, ST_PACE, ST_IDLE1, ST_SLEEP, ST_N };
static const char * const sdr_st_name[ST_N] = { "check", "copy", "idle before", "arm", "queue", "pace", "idle after", "sleep" };
static struct {
	ktime_t t0, last;
	u32 low, low_us;			/* fewest words in the ring at a check while there was more to send, and when */
	unsigned long nv, niv;			/* context switches at the last mark */
	struct { u32 ns, at_us, cpu, nv, niv; u64 sum; } st[ST_N];
} sdr_stat;

static void sdr_mark(int step)
{
	ktime_t now = ktime_get();
	u32 ns = ktime_to_ns(ktime_sub(now, sdr_stat.last));

	sdr_stat.st[step].sum += ns;
	if (ns > sdr_stat.st[step].ns) {
		sdr_stat.st[step].ns = ns;
		sdr_stat.st[step].at_us = ktime_us_delta(now, sdr_stat.t0);
		sdr_stat.st[step].cpu = raw_smp_processor_id();
		sdr_stat.st[step].nv = current->nvcsw - sdr_stat.nv;
		sdr_stat.st[step].niv = current->nivcsw - sdr_stat.niv;
	}
	sdr_stat.nv = current->nvcsw;
	sdr_stat.niv = current->nivcsw;
	sdr_stat.last = now;
}

static int sdr_stat_show(struct seq_file *m, void *v)
{
	int i;

	seq_printf(m, "low %u words at %u us\n", sdr_stat.low, sdr_stat.low_us);
	for (i = 0; i < ST_N; i++)
		seq_printf(m, "%-12s max %8u ns at %8u us cpu %2u switches %u+%u, total %llu us\n", sdr_st_name[i], sdr_stat.st[i].ns,
			   sdr_stat.st[i].at_us, sdr_stat.st[i].cpu, sdr_stat.st[i].nv, sdr_stat.st[i].niv, div_u64(sdr_stat.st[i].sum, 1000));
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(sdr_stat);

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
	sdr_mark(ST_IDLE0);
	dev->mt76.queue_ops->tx_cleanup(&dev->mt76, q, false);
	memcpy(sdr_pda_buf, data, len);
	mt76_wr(dev, 0x54000800, addr);
	mt76_wr(dev, 0x54000804, len);
	sdr_mark(ST_ARM);
	next = ktime_get();
	for (off = 0; off < len; off += n) {
		n = min(len - off, piece);
		while (gap && ktime_before(ktime_get(), next))
			cpu_relax();
		sdr_mark(ST_PACE);
		next = ktime_add_ns(ktime_get(), gap);
		err = sdr_pda_queue(dev, off, n);
		if (err) {
			sdr_pda_bad = true;	/* armed but not fed */
			return err;
		}
		sdr_mark(ST_QUEUE);
	}
	err = sdr_pda_idle(dev);
	sdr_mark(ST_IDLE1);
	return err;
}

/* Words per message while DPLAY streams: one slows the program's DC stores (21.6 -> ~34 cycles), so its length sets how
 * far the program falls behind (it can't see it: the stores queue behind it on the bus). Messages are spaced to 1.25 x
 * the play rate. QPSK EVM at 5 MS/s: 16 or 32 words 8.3-9.5 %, 8 words 6.3-6.7 %. debugfs dplay_chunk. */
static u32 sdr_dplay_chunk = 8;
/* blocks of 4096 samples between two re-arms of the TX path by the program; 0 (default): never. debugfs dplay_rearm */
static u32 sdr_dplay_rearm;
#define SDR_DPLAY_TAG	BIT(14)	/* spare bit of a ring word: the parity of its lap, how the program sees it is new */

/* DPLAY (program command 8), header 'PLYD', otherwise as 'PLYC': the ring is in data RAM, where reading it costs the
 * program no bus time. LOOP: the buffer is exactly one ring and repeats until LOOP samples are out, without any
 * transfer while it plays (header 'PLYL'). Called with the lock held, the null, period, count and limit already in the mailbox. */
static int sdr_dplay(struct mt7921_sdr *s, const u32 __user *src, u32 count, u32 maxus, u32 *buf, u32 loop)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, wr = 0, done = mt76_rr(dev, mb + SDR_MB_DONE), k;
	u32 chunk = clamp_t(u32, sdr_dplay_chunk, 8, SDR_DPLAY_CHUNK);
	/* ns per message: chunk samples x period (1/256 cycle of 7.8125 ns) / 1.25 */
	u32 gap = div_u64((u64)chunk * mt76_rr(dev, mb + SDR_MB_DAC + 16) * 25, 1024);
	bool started = false, stopped = false;
	u32 null = (mt76_rr(dev, mb + SDR_MB_DAC + 8) & 0xfff) | (mt76_rr(dev, mb + SDR_MB_DAC + 12) & 0xfff) << 16;
	u32 pad, i, level;
	unsigned long end = jiffies + msecs_to_jiffies(maxus / 1000 + 1000);
	int err, ret = 0;

	memset(&sdr_stat, 0, sizeof(sdr_stat));
	sdr_stat.low = SDR_DPLAY_WORDS;
	sdr_stat.last = ktime_get();
	for (;;) {
		if (started && mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 &&
		    mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY) {
			if (stopped)
				mt76_wr(dev, mb + SDR_MB_DAC + 40, 2);	/* the program calls it an underrun */
			return ret;
		}
		if (time_after(jiffies, end)) {
			dev_err(dev->mt76.dev, "sdr: dplay not done (phase %#x): TX may be on until sdr-down\n",
				mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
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
		if (started && k && level < sdr_stat.low) {
			sdr_stat.low = level;
			sdr_stat.low_us = ktime_us_delta(ktime_get(), sdr_stat.t0);
		}
		sdr_mark(ST_CHECK);
		if (!stopped && k && level + pad <= SDR_DPLAY_WORDS) {
			memset(buf + k, 0, (pad - k) * 4);
			err = copy_from_user(buf, src + wr, k * 4) ? -EFAULT : 0;
			for (i = 0; i < pad; i++)
				buf[i] = (buf[i] & ~SDR_DPLAY_TAG) | (wr / SDR_DPLAY_WORDS % 2 ? SDR_DPLAY_TAG : 0);
			sdr_mark(ST_COPY);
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
			memset(sdr_stat.st, 0, sizeof(sdr_stat.st));	/* the priming isn't of interest */
			sdr_stat.t0 = sdr_stat.last = ktime_get();
			continue;
		}
		usleep_range(50, 100);
		sdr_mark(ST_SLEEP);
	}
}

/* play: the program's command 4. After the host has started the TX tone, write one buffer: a header
 * { 0x59414c50 'PLAY', PERIOD (1/256 us, 0 = free-running), MAXUS, NULL } (u32 LE) and then the samples as
 * ready DC words (I [11:0], Q [27:16]). The ring (SDR_PLAY_RING) is primed, the command started, and the
 * rest copied in as the program frees room; NULL is written when it ends. Blocks until the program is done;
 * a signal sets its stop word. Read the results from "dac" (end 4 = underrun). */
static ssize_t sdr_dbg_play_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	struct mt792x_dev *dev = s->dev;
	void __iomem *ring = dev->mt76.mmio.regs + SDR_PLAY_RING;
	u32 mb = SDR_MAILBOX, hdr[4], count, wr = 0, done;
	const u32 __user *src = (const u32 __user *)(ub + sizeof(hdr));
	unsigned long end;
	bool stopped = false, cyc, trace, dram, loop;
	u32 total = 0;
	u32 interp;
	ssize_t ret = n;
	u32 *buf;
	int i;

	if (n < sizeof(hdr) + 4 || (n - sizeof(hdr)) % 4 || copy_from_user(hdr, ub, sizeof(hdr)))
		return -EINVAL;
	count = (n - sizeof(hdr)) / 4;
	/* 'PLAY': PERIOD in 1/256 us; 'PLYC': in 1/256 cycle of the 128 MHz core clock (paced on $PFMC0);
	 * 'P' 'L' 'I' s (s 1..3): cycle-paced, each ring word interpolated linearly to 2^s outputs, PERIOD per output */
	interp = (hdr[0] & 0x00ffffff) == 0x00494c50 && ((hdr[0] >> 24) & 0x7f) >= 1 && ((hdr[0] >> 24) & 0x7f) <= 3 ?
		 (hdr[0] >> 24) & 0x7f : 0;
	trace = interp && (hdr[0] >> 31);	/* +0x80 in s: lateness of the first 4096 outputs, left in the ring */
	loop = hdr[0] == 0x4c594c50;	/* 'PLYL': one data RAM ring (24576 words), repeated for MAXUS - 100 ms */
	dram = hdr[0] == 0x44594c50 || loop;	/* 'PLYD': as 'PLYC', ring in data RAM */
	if (loop && (count != SDR_DPLAY_WORDS || hdr[2] <= 100000))
		return -EINVAL;
	cyc = hdr[0] == 0x43594c50 || interp || dram;
	if ((hdr[0] != 0x59414c50 && !cyc) || hdr[1] > SDR_DAC_MAX_PERIOD * (cyc ? 128 : 1) || (cyc && !hdr[1]) ||
	    !hdr[2] || hdr[2] > 8000000)
		return -EINVAL;
	buf = kmalloc(SDR_PLAY_WORDS * 4, GFP_KERNEL);
	if (!buf)
		return -ENOMEM;
	mutex_lock(&s->lock);
	if (!s->up || s->streaming) {
		ret = -EBUSY;
		goto out;
	}
	s->err = 0;
	memset(sdr_dac_res, 0, sizeof(sdr_dac_res));
	if (dram) {
		mt76_wr(dev, mb + SDR_MB_DAC + 8, sign_extend32(hdr[3] & 0xfff, 11));
		mt76_wr(dev, mb + SDR_MB_DAC + 12, sign_extend32((hdr[3] >> 16) & 0xfff, 11));
		if (loop)
			total = div_u64((u64)(hdr[2] - 100000) * 128 * 256, hdr[1]);
		mt76_wr(dev, mb + SDR_MB_DAC + 16, hdr[1]);
		mt76_wr(dev, mb + SDR_MB_DAC + 20, loop ? total : count);
		mt76_wr(dev, mb + SDR_MB_DAC + 24, hdr[2]);
		mt76_wr(dev, mb + SDR_MB_DAC + 0, sdr_dplay_rearm);
		mt76_wr(dev, mb + SDR_MB_DAC + 48, 0);
		mt76_wr(dev, mb + SDR_MB_DAC + 44, loop ? 0 : SDR_DPLAY_TAG);
		mt76_wr(dev, mb + SDR_MB_DAC + 72, 0);	/* dac_end copies from a nonzero address here */
		i = sdr_dplay(s, src, count, hdr[2], buf, total);
		if (i)
			ret = i;
		goto results;
	}
	/* prime the ring */
	wr = min_t(u32, count, SDR_PLAY_WORDS);
	if (copy_from_user(buf, src, wr * 4)) {
		ret = -EFAULT;
		goto out;
	}
	__iowrite32_copy(ring, buf, wr);
	mt76_wr(dev, mb + SDR_MB_DAC + 8, sign_extend32(hdr[3] & 0xfff, 11));
	mt76_wr(dev, mb + SDR_MB_DAC + 12, sign_extend32((hdr[3] >> 16) & 0xfff, 11));
	mt76_wr(dev, mb + SDR_MB_DAC + 16, hdr[1]);
	mt76_wr(dev, mb + SDR_MB_DAC + 20, count);
	mt76_wr(dev, mb + SDR_MB_DAC + 24, hdr[2]);
	mt76_wr(dev, mb + SDR_MB_DAC + 28, 0);
	for (i = 0; i < 3; i++)
		mt76_wr(dev, mb + SDR_MB_DAC + 32 + 4 * i, 0);
	mt76_wr(dev, mb + SDR_MB_DAC + 44, wr);
	mt76_wr(dev, mb + SDR_MB_DAC + 48, 0);
	mt76_wr(dev, mb + SDR_MB_DAC + 56, cyc);
	mt76_wr(dev, mb + SDR_MB_DAC + 68, interp ? interp + 1 : 0);
	mt76_wr(dev, mb + SDR_MB_DAC + 72, trace ? 0x02044000 : 0);
	done = mt76_rr(dev, mb + SDR_MB_DONE);
	mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_PLAY);
	end = jiffies + msecs_to_jiffies(hdr[2] / 1000 + 1000);
	for (;;) {
		u32 rd, room, k;

		if (mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 &&
		    mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY)
			break;
		if (!stopped && signal_pending(current)) {
			mt76_wr(dev, mb + SDR_MB_DAC + 28, 1);
			stopped = true;
		}
		if (time_after(jiffies, end)) {
			mt76_wr(dev, mb + SDR_MB_DAC + 28, 1);
			dev_err(dev->mt76.dev, "sdr: play command not done (phase %#x): stop set, TX may be on until sdr-down\n",
				mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
			ret = -EIO;
			break;
		}
		rd = mt76_rr(dev, mb + SDR_MB_DAC + 48);
		room = SDR_PLAY_WORDS - (wr - rd);
		k = min3(room, count - wr, SDR_PLAY_WORDS - (wr % SDR_PLAY_WORDS));
		if (!stopped && k >= 64 && room <= SDR_PLAY_WORDS) {
			if (copy_from_user(buf, src + wr, k * 4)) {
				mt76_wr(dev, mb + SDR_MB_DAC + 28, 1);
				stopped = true;
				ret = -EFAULT;
				continue;
			}
			__iowrite32_copy(ring + 4 * (wr % SDR_PLAY_WORDS), buf, k);
			wmb();
			wr += k;
			mt76_wr(dev, mb + SDR_MB_DAC + 44, wr);
			continue;
		}
		if (!stopped && count - wr && count - wr < 64 && room >= count - wr) {
			k = count - wr;
			if (!copy_from_user(buf, src + wr, k * 4)) {
				__iowrite32_copy(ring + 4 * (wr % SDR_PLAY_WORDS), buf, k);
				wmb();
				wr += k;
				mt76_wr(dev, mb + SDR_MB_DAC + 44, wr);
			}
			continue;
		}
		usleep_range(100, 200);
	}
results:
	for (i = 0; i < 3; i++)
		sdr_dac_res[i] = mt76_rr(dev, mb + SDR_MB_DAC + 32 + 4 * i);
	sdr_dac_res[3] = mt76_rr(dev, mb + SDR_MB_DAC + 52);
	sdr_dac_res[4] = mt76_rr(dev, mb + SDR_MB_DAC + 60);
	sdr_dac_res[5] = mt76_rr(dev, mb + SDR_MB_DAC + 64);
	sdr_dac_res[6] = mt76_rr(dev, mb + SDR_MB_DAC + 76);
out:
	mutex_unlock(&s->lock);
	kfree(buf);
	return ret;
}

/* probe: write "0" (read $CPU_VER, $PSW, $MSC_CFG) or "1" (also count cycles over 100 ms if the PFM option is
 * there); read "cpu_ver psw msc_cfg cycles_per_100ms pfm_ctl" in hex. A timeout leaves s->err set: sdr-down. */
static u32 sdr_probe_res[5];

static ssize_t sdr_dbg_probe_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[64];
	int len = scnprintf(buf, sizeof(buf), "%08x %08x %08x %08x %08x\n", sdr_probe_res[0], sdr_probe_res[1],
			    sdr_probe_res[2], sdr_probe_res[3], sdr_probe_res[4]);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

static ssize_t sdr_dbg_probe_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, done, stage;
	unsigned long end;
	ssize_t ret = n;
	int i;

	if (kstrtou32_from_user(ub, n, 0, &stage) || stage > 1)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (!s->up || s->streaming || s->err) {
		ret = -EBUSY;
		goto out;
	}
	mt76_wr(dev, mb + SDR_MB_DAC, stage);
	done = mt76_rr(dev, mb + SDR_MB_DONE);
	mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_PROBE);
	end = jiffies + msecs_to_jiffies(1000);
	while (!(mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 && mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY)) {
		if (time_after(jiffies, end)) {
			dev_err(dev->mt76.dev, "sdr: probe not done (phase %#x)\n", mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
			ret = -EIO;
			goto out;
		}
		usleep_range(500, 1000);
	}
	for (i = 0; i < 5; i++)
		sdr_probe_res[i] = mt76_rr(dev, mb + SDR_MB_RESULT + 4 * i);
out:
	mutex_unlock(&s->lock);
	return ret;
}

static const struct file_operations sdr_dbg_probe_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_probe_read, .write = sdr_dbg_probe_write,
	.llseek = default_llseek,
};

/* bench: write "ADDR OP ITERS [VALUE]" (hex ADDR; OP 0 store, 1 load, 2 store+dsb; ITERS x 16 accesses, <= 65536);
 * read the cycles taken (128 MHz). Stores only to the tone DC word (never with the tone running: the caller's job),
 * scratch data RAM and the PLAY ring; loads also from TIMER. */
static u32 sdr_bench_res;

static ssize_t sdr_dbg_bench_read(struct file *f, char __user *ub, size_t n, loff_t *pos)
{
	char buf[24];
	int len = scnprintf(buf, sizeof(buf), "%u\n", sdr_bench_res);

	return simple_read_from_buffer(ub, n, pos, buf, len);
}

static ssize_t sdr_dbg_bench_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, done, addr, op, iters, val = 0, dma = 0;
	void *junk = NULL;
	unsigned long end;
	ssize_t ret = n;
	char buf[64];

	if (n >= sizeof(buf) || copy_from_user(buf, ub, n))
		return -EINVAL;
	buf[n] = 0;
	if (sscanf(buf, "%x %u %u %x %x", &addr, &op, &iters, &val, &dma) < 3 || op > 10 || !iters || iters > 65536)
		return -EINVAL;
	if (!(((addr == 0x8308fc08 || addr == 0x02043140) && op != 4) || addr == 0x00403c00 || addr == 0x02043200 ||
	      ((addr == 0x02044000 || addr == 0x0204c000 || addr == 0x02054000 || addr == 0x00930000) && op == 1) ||
	      ((addr == 0x89020068) && (op == 1 || op == 4))))
		return -EPERM;
	/* DMA: keep the PDA writing 4 KB there meanwhile (the DPLAY ring, or ILM far past the program) */
	if (dma && dma != 0x02044000 && dma != 0x0204c000 && dma != 0x02054000 && dma != 0x00930000)
		return -EPERM;
	if (dma) {
		junk = kzalloc(4096, GFP_KERNEL);
		if (!junk)
			return -ENOMEM;
	}
	mutex_lock(&s->lock);
	if (!s->up || s->streaming || s->err) {
		ret = -EBUSY;
		goto out;
	}
	mt76_wr(dev, mb + SDR_MB_DAC + 0, addr);
	mt76_wr(dev, mb + SDR_MB_DAC + 4, op);
	mt76_wr(dev, mb + SDR_MB_DAC + 8, iters);
	mt76_wr(dev, mb + SDR_MB_DAC + 12, val);
	done = mt76_rr(dev, mb + SDR_MB_DONE);
	mt76_wr(dev, mb + SDR_MB_CMD, SDR_CMD_BENCH);
	end = jiffies + msecs_to_jiffies(2000);
	while (!(mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 && mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY)) {
		if (time_after(jiffies, end)) {
			dev_err(dev->mt76.dev, "sdr: bench not done (phase %#x)\n", mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
			ret = -EIO;
			goto out;
		}
		if (dma && sdr_pda_send(dev, dma, junk, 4096, 4096, 0)) {
			s->err = -EIO;
			ret = -EIO;
			goto out;
		}
		if (!dma)
			usleep_range(500, 1000);
	}
	sdr_bench_res = mt76_rr(dev, mb + SDR_MB_RESULT);
out:
	mutex_unlock(&s->lock);
	kfree(junk);
	return ret;
}

static const struct file_operations sdr_dbg_bench_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_bench_read, .write = sdr_dbg_bench_write,
	.llseek = default_llseek,
};

static int sdr_cmd_wait(struct mt7921_sdr *s, u32 cmd, const char *what)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, done = mt76_rr(dev, mb + SDR_MB_DONE);
	unsigned long end = jiffies + msecs_to_jiffies(1000);

	mt76_wr(dev, mb + SDR_MB_CMD, cmd);
	while (!(mt76_rr(dev, mb + SDR_MB_DONE) == done + 1 && mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY)) {
		if (time_after(jiffies, end)) {
			dev_err(dev->mt76.dev, "sdr: %s not done (phase %#x)\n", what, mt76_rr(dev, mb + SDR_MB_PHASE));
			s->err = -EIO;
			return -EIO;
		}
		usleep_range(200, 500);
	}
	return 0;
}

/* copy: write "ADDR WORDS" (hex ADDR in data RAM 0x02040000..0x0205ffff, WORDS <= 4096): the program copies them
 * into the PLAY ring (BAR0 0x83c00), where the host reads them. */
static ssize_t sdr_dbg_copy_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	u32 addr, words;
	char buf[48];
	ssize_t ret = n;

	if (n >= sizeof(buf) || copy_from_user(buf, ub, n))
		return -EINVAL;
	buf[n] = 0;
	if (sscanf(buf, "%x %u", &addr, &words) != 2 || !words || words > 4096 || addr & 3 ||
	    addr < 0x02040000 || addr + 4 * words > 0x02060000)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (!s->up || s->streaming || s->err) {
		ret = -EBUSY;
		goto out;
	}
	mt76_wr(s->dev, SDR_MAILBOX + SDR_MB_DAC + 0, addr);
	mt76_wr(s->dev, SDR_MAILBOX + SDR_MB_DAC + 4, words);
	if (sdr_cmd_wait(s, SDR_CMD_COPY, "copy"))
		ret = -EIO;
out:
	mutex_unlock(&s->lock);
	return ret;
}

static const struct file_operations sdr_dbg_copy_fops = {
	.owner = THIS_MODULE, .open = simple_open, .write = sdr_dbg_copy_write, .llseek = default_llseek,
};

/* pda: write "ADDR LEN SEED" (hex): aim the download agent (PDA, 0x54000800 address, +4 length) at data RAM
 * 0x02044000..0x02047fff and send LEN bytes of a pattern (word i = SEED + i * 0x9e3779b1) as FW_SCATTER,
 * the way the program image itself is loaded. Logs the PDA registers before and after. Test of a host -> data
 * RAM path that doesn't cost the program bus time. */
static ssize_t sdr_dbg_pda_write(struct file *f, const char __user *ub, size_t n, loff_t *pos)
{
	struct mt7921_sdr *s = f->private_data;
	struct mt792x_dev *dev = s->dev;
	u32 addr, len, seed, *pat, i, reps = 1, chunk = 0, k;
	char buf[64];
	ssize_t ret = n;
	struct mt76_queue *q = dev->mt76.q_mcu[MT_MCUQ_FWDL];
	static struct { u32 idx, st; s64 ns; } tr[200];
	u32 nt = 0;
	ktime_t t0;
	int err = 0;

	if (n >= sizeof(buf) || copy_from_user(buf, ub, n))
		return -EINVAL;
	buf[n] = 0;
	if (sscanf(buf, "%x %x %x %u %x", &addr, &len, &seed, &reps, &chunk) < 3 || !len || len & 3 || addr & 3 ||
	    addr < 0x02044000 || addr + len > 0x02060000 || !reps || reps > 100000)
		return -EINVAL;
	if (!chunk || chunk > len || len % chunk || chunk & 3)
		chunk = len;
	pat = kmalloc(len, GFP_KERNEL);
	if (!pat)
		return -ENOMEM;
	for (i = 0; i < len / 4; i++)
		pat[i] = seed + i * 0x9e3779b1;
	mutex_lock(&s->lock);
	if (!s->up || s->streaming || s->err) {
		ret = -EBUSY;
		goto out;
	}
	dev_info(dev->mt76.dev, "sdr: pda before (glo %08x): %08x %08x %08x %08x %08x %08x\n", mt76_rr(dev, 0x54000208), mt76_rr(dev, 0x54000800),
		 mt76_rr(dev, 0x54000804), mt76_rr(dev, 0x54000808), mt76_rr(dev, 0x5400080c),
		 mt76_rr(dev, 0x54000814), mt76_rr(dev, 0x54000820));
	t0 = ktime_get();
	for (i = 0; i < reps && !err; i++)
		for (k = 0; k < len && !err; k += chunk) {	/* REPS x the buffer, CHUNK bytes per arm + scatter */
			err = sdr_pda_idle(dev);
			if (err)
				break;
			mt76_wr(dev, 0x54000800, addr + k);
			mt76_wr(dev, 0x54000804, chunk);
			err = mt76_mcu_send_firmware(&dev->mt76, MCU_CMD(FW_SCATTER), (u8 *)pat + k, chunk);
			if (reps == 1 && chunk == len)	/* single transfer: how ring and status move */
				for (nt = 0; nt < ARRAY_SIZE(tr); nt++) {
					tr[nt].idx = readl(&q->regs->dma_idx);
					tr[nt].st = mt76_rr(dev, 0x54000808);
					tr[nt].ns = ktime_to_ns(ktime_sub(ktime_get(), t0));
				}
		}
	if (!err)
		err = sdr_pda_idle(dev);
	for (i = 0; i < nt; i++)
		if (!i || tr[i].idx != tr[i - 1].idx || tr[i].st != tr[i - 1].st)
			dev_info(dev->mt76.dev, "sdr: pda t %lld ns ring %u/%u status %08x\n", tr[i].ns,
				 tr[i].idx, q->head, tr[i].st);
	dev_info(dev->mt76.dev, "sdr: pda %u x %u bytes in %u-byte chunks: %lld us\n", reps, len, chunk,
		 ktime_us_delta(ktime_get(), t0));
	dev_info(dev->mt76.dev, "sdr: pda after (send %d): %08x %08x %08x %08x %08x %08x\n", err,
		 mt76_rr(dev, 0x54000800), mt76_rr(dev, 0x54000804), mt76_rr(dev, 0x54000808),
		 mt76_rr(dev, 0x5400080c), mt76_rr(dev, 0x54000814), mt76_rr(dev, 0x54000820));
	if (err)
		ret = err;
out:
	mutex_unlock(&s->lock);
	kfree(pat);
	return ret;
}

static const struct file_operations sdr_dbg_pda_fops = {
	.owner = THIS_MODULE, .open = simple_open, .write = sdr_dbg_pda_write, .llseek = default_llseek,
};

static const struct file_operations sdr_dbg_play_fops = {
	.owner = THIS_MODULE, .open = simple_open, .write = sdr_dbg_play_write, .llseek = default_llseek,
};

static const struct file_operations sdr_dbg_dac_fops = {
	.owner = THIS_MODULE, .open = simple_open, .read = sdr_dbg_dac_read, .write = sdr_dbg_dac_write,
	.llseek = default_llseek,
};

int sdr_service_setup(struct mt7921_sdr *s)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	u8 *ring;
	int ret;

	init_waitqueue_head(&r->ring_wq);
	ring = vzalloc(SDR_RING_SIZE);
	if (!ring)
		return -ENOMEM;
	r->ring_size = SDR_RING_SIZE;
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
	sdr_svc = s;
	s->up = true;
	sdr_dbg = debugfs_create_dir("mt7921_sdr", NULL);
	debugfs_create_file("phy", 0600, sdr_dbg, s, &sdr_dbg_phy_fops);
	debugfs_create_file("rf", 0600, sdr_dbg, s, &sdr_dbg_rf_fops);
	debugfs_create_file("dac", 0600, sdr_dbg, s, &sdr_dbg_dac_fops);
	debugfs_create_u32("dplay_chunk", 0600, sdr_dbg, &sdr_dplay_chunk);
	debugfs_create_u32("dplay_rearm", 0600, sdr_dbg, &sdr_dplay_rearm);
	debugfs_create_file("dplay_stat", 0400, sdr_dbg, NULL, &sdr_stat_fops);
	debugfs_create_file("play", 0200, sdr_dbg, s, &sdr_dbg_play_fops);
	debugfs_create_file("probe", 0600, sdr_dbg, s, &sdr_dbg_probe_fops);
	debugfs_create_file("bench", 0600, sdr_dbg, s, &sdr_dbg_bench_fops);
	debugfs_create_file("copy", 0200, sdr_dbg, s, &sdr_dbg_copy_fops);
	debugfs_create_file("pda", 0200, sdr_dbg, s, &sdr_dbg_pda_fops);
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
	ring = r->ring;
	WRITE_ONCE(r->ring, NULL);
	msleep(50);		/* let a NAPI pass still copying a late event finish */
	vfree(ring);
	sdr_undo_restore(s);
	mutex_unlock(&s->lock);
	wake_up_interruptible(&r->ring_wq);
	sdr_svc = NULL;
}
