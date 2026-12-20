// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 / MT7921 SDR mode: A-die and PHY state. Every write is logged in an undo log first. */

#include "sdr_internal.h"

struct sdr_rfv { u8 port; u16 addr; u32 val; };
struct sdr_rfr { u8 port; u16 addr; };
#include "sdr_tables.h"
#include "sdr_tables_mt7961.h"

/* A-die SPI bridge (BirriaSDR): command/data/result at +0x10, or +0x50 for TOP (port 5).
 * Writing the data word launches the transfer. Port 1 = firmware bank 0, port 0 = bank 1. */
static int sdr_bridge(struct mt792x_dev *dev, u8 port, u16 reg, u32 *val, bool write)
{
	u32 cmd = SDR_RF_BRIDGE + (port == 5 ? 0x50 : 0x10);
	u32 busy = port == 5 ? BIT(5) : BIT(1), ctl;

	if (!mt76_poll(dev, SDR_RF_BRIDGE, busy, 0, 1000))
		return -ETIMEDOUT;
	ctl = mt76_rr(dev, cmd);
	mt76_wr(dev, cmd, (ctl & 0xffff0000) | port << 13 | reg | (write ? 0 : 0x1000));
	mt76_wr(dev, cmd + 4, write ? *val : 0);
	if (!mt76_poll(dev, SDR_RF_BRIDGE, busy, 0, 1000))
		return -ETIMEDOUT;
	if (!write)
		*val = mt76_rr(dev, cmd + 8);
	return 0;
}

void sdr_undo_note(struct mt7921_sdr *s, u8 kind, u8 port, u32 addr, u32 val)
{
	int i;

	for (i = 0; i < s->nundo; i++)
		if (s->undo[i].kind == kind && s->undo[i].port == port && s->undo[i].addr == addr)
			return;
	if (s->nundo < SDR_UNDO_MAX)
		s->undo[s->nundo++] = (struct sdr_undo){ kind, port, addr, val };
	else
		s->undo_full = true;	/* callers stop writing: this one can't be restored */
}

/* Newest first, so a register written twice ends at its original value. */
void sdr_undo_restore(struct mt7921_sdr *s)
{
	int i, rf = 0, mcu = 0, fail = 0;
	bool mcu_ok = true;

	for (i = s->nundo - 1; i >= 0; i--) {
		struct sdr_undo *u = &s->undo[i];
		u32 v = u->val;

		switch (u->kind) {
		case SDR_UNDO_RF:
			if (sdr_bridge(s->dev, u->port, u->addr, &v, true))
				fail++;
			else
				rf++;
			break;
		case SDR_UNDO_MCU:
			if (!mcu_ok) {
				fail++;
				break;
			}
			s->err = 0;
			sdr_mcu_op(s, u->addr, ~0u, v);
			if (s->err) {
				mcu_ok = false;	/* one timeout: the program is gone, stop asking */
				fail++;
			} else {
				mcu++;
			}
			break;
		}
	}
	dev_info(s->dev->mt76.dev, "sdr: undo: restored %d rf, %d mcu registers, %d failed\n",
		 rf, mcu, fail);
	s->nundo = 0;
}

u32 sdr_rf_rd(struct mt7921_sdr *s, u8 port, u16 reg)
{
	u32 v = 0;

	if (!s->err && sdr_bridge(s->dev, port, reg, &v, false)) {
		dev_err(s->dev->mt76.dev, "sdr: bridge timeout reading %u/%03x\n", port, reg);
		s->err = -ETIMEDOUT;
	}
	return v;
}

void sdr_rf_wr(struct mt7921_sdr *s, u8 port, u16 reg, u32 val)
{
	u32 before = sdr_rf_rd(s, port, reg);

	if (s->err)
		return;
	sdr_undo_note(s, SDR_UNDO_RF, port, reg, before);
	if (s->undo_full) {
		s->err = -ENOSPC;
		return;
	}
	if (sdr_bridge(s->dev, port, reg, &val, true)) {
		dev_err(s->dev->mt76.dev, "sdr: bridge timeout writing %u/%03x\n", port, reg);
		s->err = -ETIMEDOUT;
		return;
	}
	if (!s->quiet)
		dev_dbg(s->dev->mt76.dev, "sdr: rf %u/%03x %08x -> %08x\n", port, reg, before,
			sdr_rf_rd(s, port, reg));
}

static void sdr_rf_upd(struct mt7921_sdr *s, u8 port, u16 reg, u32 clear, u32 set)
{
	u32 v = sdr_rf_rd(s, port, reg);

	sdr_rf_wr(s, port, reg, (v & ~clear) | set);
}

/* PHY (0x83xxxxxx) read-modify-write through the program, before value noted for undo. */
void sdr_phy_upd(struct mt7921_sdr *s, u32 addr, u32 clear, u32 set)
{
	u32 before = sdr_mcu_op(s, addr, 0, 0);

	if (s->err)
		return;
	sdr_undo_note(s, SDR_UNDO_MCU, 0, addr, before);
	if (s->undo_full) {
		s->err = -ENOSPC;
		return;
	}
	sdr_mcu_op(s, addr, clear, set);
}

/* One band's vendor-firmware A-die state, read on this die (tools/adie_scan.sh, tools/gen_tables.py),
 * and its synthesizer: word = hz * 2^21 / word_den (VCO at 2f on 2.4 GHz, 1.2f on 5 and 6 GHz; 60 MHz
 * reference, 20 fractional bits), calibration count 0xc6c = hz * cal_num / cal_den - 2. 6 GHz uses the
 * 5 GHz synthesizer law (the vendor's readback matches on 5955, 6175 and 6415 MHz) with its own channel
 * table: the VCO band code there falls with frequency. phy: column of sdr_phy_band (0/1/2). */
struct sdr_band {
	const char *name;
	u64 lo, hi;
	u32 word_den, cal_num, cal_den;
	int phy;
	const struct sdr_rfv *band;
	int nband;
	const u16 *mhz;
	int nch;
	const struct sdr_rfr *reg;
	const u32 *val;		/* [reg][channel] */
	int nreg;
};

#define SDR_BAND(n, t, lo_, hi_, den, cn, cd, p) {				\
	.name = #n, .lo = lo_, .hi = hi_, .word_den = den, .cal_num = cn, .cal_den = cd,	\
	.phy = p, .band = sdr_##n##_band##t, .nband = ARRAY_SIZE(sdr_##n##_band##t),	\
	.mhz = sdr_##n##_mhz##t, .nch = ARRAY_SIZE(sdr_##n##_mhz##t), .reg = sdr_##n##_reg##t,	\
	.val = &sdr_##n##_val##t[0][0], .nreg = ARRAY_SIZE(sdr_##n##_reg##t) }

#define SDR_BAND_6G	2
/* MT7922 port 1 0xc04 and 0xc08 [31:21] at 5955 MHz, the same in both (sdr_6g_val) */
static const u32 sdr_vco_5955 = 1686U << 21;
static const struct sdr_band sdr_bands[] = {
	SDR_BAND(2g, , 2390000000ULL, 2500000000ULL, 60000000, 1, 125000, 0),
	SDR_BAND(5g, , 5150000000ULL, 5924999999ULL, 100000000, 3, 625000, 1),
	SDR_BAND(6g, , 5925000000ULL, 6440000000ULL, 100000000, 3, 625000, 2),
};
static const struct sdr_band sdr_bands_mt7961[] = {
	SDR_BAND(2g, _mt7961, 2390000000ULL, 2500000000ULL, 60000000, 1, 125000, 0),
	SDR_BAND(5g, _mt7961, 5150000000ULL, 5945000000ULL, 100000000, 3, 625000, 1),
};

/* PHY fields the vendor firmware sets per band (2437 against 5180/5500/5785 and 5955/6175/6415 MHz, the
 * scanned ranges 0x8300/0x8301 0x000-0xffc, 0x8308/0x8309 0x0000-0x1ffc, 0x830a 0x0000-0x3ffc and
 * 0xd000-0xdffc): address, field, 2.4, 5 and 6 GHz value. Chain 1's 0x83091000 band bit stays clear in
 * all three. */
static const u32 sdr_phy_band[][5] = {
	{ 0x830000d4, 0x01f00000, 0x01300000, 0x00c00000, 0x00c00000 },	/* chain 0 CSD */
	{ 0x830100d4, 0x01f00000, 0x01300000, 0x00c00000, 0x00c00000 },	/* chain 1 CSD */
	{ 0x8300016c, 0x00000200, 0, 0x00000200, 0x00000200 },
	{ 0x8301016c, 0x00000200, 0, 0x00000200, 0x00000200 },
	{ 0x83081000, 0x10000000, 0, 0x10000000, 0x10000000 },		/* chain 0 band bit */
	{ 0x830a0004, 0x10000000, 0x10000000, 0, 0 },
	{ 0x830a0050, 0x00000004, 0x00000004, 0, 0 },
	{ 0x830ad464, 0x00010000, 0, 0x00010000, 0x00010000 },
	/* from here on not on the MT7921 (SDR_PHY_MT7961_ROWS): its vendor firmware leaves this one 0 */
	{ 0x830ad468, 0x00010000, 0, 0x00010000, 0x00010000 },
	/* 6 GHz only: the vendor also changes 0x83081034, 0x83081160, 0x83081164 and twelve 0x830a00xx words,
	 * but in SDR mode those read 0 or a live value and keep no write; this one does. Written only when
	 * entering 6 GHz; leaving it puts back the value from before the first write (the undo log), so 2.4
	 * and 5 GHz keep the SDR-mode state they always ran on. SDR_PHY_6G_ROW is its index. */
	{ 0x830a0080, 0x000000b0, 0x00000020, 0x00000020, 0x00000090 },
};

#define SDR_PHY_6G_ROW 9
#define SDR_PHY_MT7961_ROWS 8

int sdr_rf_band_of(struct mt7921_sdr *s, u64 hz)
{
	int i;

	for (i = 0; i < s->nbands; i++)
		if (hz >= s->bands[i].lo && hz <= s->bands[i].hi)
			return i;
	return -1;
}

/* Put an A-die register back to its value from before the first SDR write (the undo log). */
static void sdr_rf_restore(struct mt7921_sdr *s, u8 port, u16 addr)
{
	int k;

	for (k = 0; k < s->nundo; k++)
		if (s->undo[k].kind == SDR_UNDO_RF && s->undo[k].port == port && s->undo[k].addr == addr) {
			sdr_rf_wr(s, port, addr, s->undo[k].val);
			return;
		}
}

/* Bring-up: no band written yet; the first tune writes one. */
int sdr_rf_stock_band(struct mt7921_sdr *s)
{
	s->bands = s->chip->mt7961 ? sdr_bands_mt7961 : sdr_bands;
	s->nbands = s->chip->mt7961 ? ARRAY_SIZE(sdr_bands_mt7961) : ARRAY_SIZE(sdr_bands);
	s->band = -1;
	return 0;
}

/* The MT7921's LO is port 0's second synthesizer, for both chains. Its tables hold no VCO band code (the MT7922's do), so every
 * tune runs the VCO calibration, in BirriaSDR's order (mt7921_tune.c, MIT, Copyright (c) 2026 Luigi C.): load the word, start,
 * wait, take the result over, stop. A-die only, so also while streaming. DONE (0xd7c bit 21) fell
 * with go and was set again 1 ms later in every run seen, also when no VCO band fits (the check at the end finds that). Wanting the
 * same result twice, 1 ms apart, is only a safeguard against a DONE left from the last run. */
static void sdr_lo_mt7961(struct mt7921_sdr *s, u32 word, u32 count)
{
	u32 back, diag = 0, last, code = 0, code0;
	bool done = false;
	int i;

	sdr_rf_upd(s, 0, 0x240, 0, 0xf0000000);
	sdr_rf_upd(s, 0, 0x204, 0, 0x00c00000);		/* second synthesizer */
	sdr_rf_upd(s, 0, 0x21c, 0, 0x00060000);
	sdr_rf_wr(s, 0, 0xcf8, 0x90);
	sdr_rf_wr(s, 0, 0xca8, 0x80000000 | word);	/* bit 31 LOAD self-clears */
	sdr_rf_wr(s, 0, 0xcac, count);

	sdr_rf_upd(s, 0, 0xd20, 4, 0);
	sdr_rf_upd(s, 0, 0xcc4, BIT(29), BIT(30));	/* go off: a tune that failed halfway may have left it on */
	sdr_rf_wr(s, 0, 0xce0, 0x42956473);
	sdr_rf_upd(s, 0, 0xcc8, 0, 1);
	sdr_rf_upd(s, 0, 0xcc4, 0, BIT(29));		/* go */
	for (i = 0; i < 100 && !s->err && !done; i++) {
		usleep_range(1000, 1200);
		last = diag;
		code0 = code;
		diag = sdr_rf_rd(s, 0, 0xd74) >> 16;
		code = sdr_rf_rd(s, 0, 0xd78) & 7;
		/* neighbouring channels are 448 or more apart in the vendor's scan */
		done = i && code == code0 && abs((int)diag - (int)last) < 64 && (sdr_rf_rd(s, 0, 0xd7c) & BIT(21));
	}
	sdr_rf_upd(s, 0, 0xcc4, BIT(29), 0);
	sdr_rf_upd(s, 0, 0xcc4, BIT(30), 0);
	sdr_rf_upd(s, 0, 0xc0c, 7 << 22, code << 22);
	sdr_rf_upd(s, 0, 0xcc8, 1, 0);
	sdr_rf_upd(s, 0, 0xd20, 0, 4);
	sdr_rf_wr(s, 0, 0xce0, 0);
	sdr_rf_upd(s, 0, 0x240, 0xf0000000, 0);		/* 0 on every channel of the vendor's */

	back = sdr_rf_rd(s, 0, 0xca8);
	diag = sdr_rf_rd(s, 0, 0xd74);
	/* [31:16] at either end of its range: no usable VCO band (BirriaSDR, which compares the whole word at 2.4 GHz) */
	if (!s->err && (!done || back != word || diag >> 16 == 0xffff || diag >> 16 == 0)) {
		dev_err(s->dev->mt76.dev, "sdr: LO calibration failed: done %d, word %08x of %08x, result %08x\n",
			done, back, word, diag);
		s->err = -EIO;
	}
}

/* Band state when the band changes (A-die, plus the PHY's 5 GHz bit, an MCU op: the caller stops
 * a running stream first), then the nearest channel's state with the VCO band code interpolated,
 * then the exact synthesizer word for hz. */
int sdr_rf_tune(struct mt7921_sdr *s, u64 hz)
{
	int b = sdr_rf_band_of(s, hz), ch = 0, lo, i, j, k;
	const struct sdr_band *bd;
	s64 khz = div_u64(hz, 1000);
	u32 word, count;

	if (b < 0)
		return -ERANGE;
	bd = &s->bands[b];
	s->err = 0;
	s->quiet = true;
	if (b != s->band || !s->hz) {		/* hz 0: the last tune failed, perhaps halfway through a band */
		if (s->streaming) {
			s->quiet = false;
			return -EBUSY;
		}
		if (s->nbands > SDR_BAND_6G && s->band >= 0 && (s->bands[s->band].phy == 2 || !s->hz) && bd->phy != 2) {
			/* leaving 6 GHz: its table also holds registers 2.4 / 5 GHz never write (some
			 * override chain 1's forced gain there), so put back all it wrote first */
			const struct sdr_band *o = &s->bands[SDR_BAND_6G];

			for (i = 0; i < o->nband && !s->err; i++)
				sdr_rf_restore(s, o->band[i].port, o->band[i].addr);
			for (i = 0; i < o->nreg && !s->err; i++)
				sdr_rf_restore(s, o->reg[i].port, o->reg[i].addr);
		}
		for (i = 0; i < bd->nband && !s->err; i++)
			sdr_rf_wr(s, bd->band[i].port, bd->band[i].addr, bd->band[i].val);
		for (j = 0; j < (s->chip->mt7961 ? SDR_PHY_MT7961_ROWS : ARRAY_SIZE(sdr_phy_band)) && !s->err; j++) {
			if (j < SDR_PHY_6G_ROW || bd->phy == 2) {
				sdr_phy_upd(s, sdr_phy_band[j][0], sdr_phy_band[j][1],
					    sdr_phy_band[j][2 + bd->phy]);
				continue;
			}
			for (k = 0; k < s->nundo; k++)	/* leaving 6 GHz: the word from before */
				if (s->undo[k].kind == SDR_UNDO_MCU && s->undo[k].addr == sdr_phy_band[j][0])
					sdr_mcu_op(s, sdr_phy_band[j][0], ~0u, s->undo[k].val);
		}
		dev_info(s->dev->mt76.dev, "sdr: %s band state: %d registers (err %d)\n",
			 bd->name, i, s->err);
	}
	for (i = 1; i < bd->nch; i++)
		if (abs(khz - bd->mhz[i] * 1000) < abs(khz - bd->mhz[ch] * 1000))
			ch = i;
	for (lo = 0; lo < bd->nch - 2 && khz >= bd->mhz[lo + 1] * 1000; lo++)
		;
	for (i = 0; i < bd->nreg && !s->err; i++) {
		u8 port = bd->reg[i].port;
		u16 a = bd->reg[i].addr;
		u32 v = bd->val[i * bd->nch + ch];

		if (port == 1 && (a == 0xc04 || a == 0xc08)) {
			/* [31:21] is a VCO band code, ~linear in frequency: interpolate between the
			 * measured channels around hz (extrapolate past the ends). On 5 GHz the vendor changes to
			 * another VCO between the last two channels, 5805 and 5825 MHz, and stays on it through
			 * 6 GHz: never interpolate across that. Nearer to 5825 its line goes to the first 6 GHz
			 * channel, nearer to 5805 the one below goes on. */
			bool top = bd->phy == 1 && ch == bd->nch - 1;
			int k0 = top ? ch : bd->phy == 1 ? min(lo, bd->nch - 3) : lo;
			u32 v0 = bd->val[i * bd->nch + k0], v1 = top ? sdr_vco_5955 : bd->val[i * bd->nch + k0 + 1];
			s64 m0 = bd->mhz[k0] * 1000, m1 = top ? 5955000 : bd->mhz[k0 + 1] * 1000;
			s64 f0 = v0 >> 21, f1 = v1 >> 21;

			f0 += div_s64((f1 - f0) * (khz - m0), m1 - m0);
			v = (v0 & 0x1fffff) | (u32)clamp_t(s64, f0, 0, 0x7ff) << 21;
		}
		sdr_rf_wr(s, port, a, v);
	}
	word = (u32)DIV_ROUND_CLOSEST_ULL(hz << 21, bd->word_den);
	count = (u32)div_u64(hz * bd->cal_num, bd->cal_den) - 2;
	sdr_rf_wr(s, 1, 0x184, (u32)khz);			/* frequency in kHz */
	if (s->chip->mt7961) {
		sdr_lo_mt7961(s, word, count);
	} else {
		sdr_rf_wr(s, 1, 0xc6c, count);			/* calibration count */
		sdr_rf_wr(s, 1, 0xc28, 0x40000000 | word);
		sdr_rf_wr(s, 1, 0xc68, 0x80000000 | word);	/* bit 31 LOAD self-clears */
	}
	s->quiet = false;
	if (s->err) {
		s->hz = 0;		/* unknown: the next START or burst has to tune */
		return -EIO;
	}
	s->band = b;
	s->hz = hz;
	return 0;
}

/* The rest of the MT7921's filter width, 40 or 80 MHz: what its vendor firmware writes (BirriaSDR issue 1). Without it the
 * 80 MSps tap repeats 40 MSps samples (BirriaSDR). The pulse takes the digital class over. */
static void sdr_filter_mt7961(struct mt7921_sdr *s, bool wide)
{
	int p;

	for (p = 0; p < 2; p++) {
		sdr_rf_upd(s, p, 0xb00, 0x3f000000, wide ? 0x20000000 : 0x10000000);
		sdr_rf_upd(s, p, 0xb04, 0x1f0000c0, wide ? 0x1f000080 : 0x0f000040);
	}
	sdr_phy_upd(s, 0x83080000, BIT(12), 0);			/* set only at 20 MHz */
	sdr_phy_upd(s, 0x830a0080, 0xf0, 0x60);			/* 6 at 80 MHz, else the 2.4 GHz channel */
	for (p = 0; p < 2; p++) {
		sdr_phy_upd(s, 0x8300c008 + (p << 16), 0, BIT(31));
		sdr_phy_upd(s, 0x8300c008 + (p << 16), BIT(31), 0);
	}
}

/* Rate = 320 MHz >> tap divider (3/2/1/0 = 40/80/160/320 MSps). Filter width code w
 * (0..3 = 20/40/80/160 MHz) goes to the analog filter on both ports and the digital class.
 * Capture route by s->chain: 0/1 = mode 0x13, tap 4/5 (one chain, after the digital gain); 2 = mode
 * 0x11, SEL 0x0e (both chains, words alternate chain 0 / chain 1, before the digital gain), its own
 * rate field RATE0 [17:16] = divider - 1 so each chain runs at rate (FINDINGS "Two chains at once").
 * The MT7921 is an 80 MHz chip: 40 and 80 MSps only. There RATE0 is the divider itself (FINDINGS "MT7921"). */
int sdr_rf_rate(struct mt7921_sdr *s, u32 rate)
{
	int div = rate == 40 ? 3 : rate == 80 ? 2 : rate == 160 ? 1 : rate == 320 ? 0 : -1;
	u32 w = div == 3 ? 1 : div == 2 ? 2 : 3;
	bool both = s->chain == 2;

	if (div < 0 || (both && div == 0) || (s->chip->mt7961 && div < 2))
		return -EINVAL;
	s->err = 0;
	sdr_rf_upd(s, 0, 0x160, 0xc0000000, w << 30);
	sdr_rf_upd(s, 1, 0x160, 0xc0000000, w << 30);
	sdr_phy_upd(s, 0x83081000, 0x0f000000, w << 24);
	sdr_phy_upd(s, 0x83091000, 0x0f000000, w << 24);
	if (s->chip->mt7961)
		sdr_filter_mt7961(s, div == 2);
	sdr_phy_upd(s, 0x830ad448, 0x000c0000, div << 18);
	sdr_phy_upd(s, 0x830ad440, 0xff, both ? 0x11 : 0x13);
	sdr_phy_upd(s, 0x830ad448, 0x00a3ffff, both ? 0x00200000 | (div - !s->chip->mt7961) << 16 | 0x0e :
						  0x00800000 | (4 + s->chain) << 8);
	if (s->err)
		return -EIO;
	s->rate = rate;
	return 0;
}

/* Gain on both chains' CSD blocks (0x83000000 + chain << 16, the layout w1700k documents for
 * MT7996): +0xc4 forces LNA/LPF (sets A and B), +0x108 [29:24] digital, +0x150 force D,
 * +0xd0 [27:24] coarse-AGC force (kept cleared). Plus BirriaSDR's A-die 0x768 clamp, on both ports. */
static const u16 sdr_gain_off[4] = { 0xc4, 0x108, 0x150, 0xd0 };
static const u32 sdr_gain_mask[4] = { 0x00f7f703, 0x3f000000, 0x8070f000, 0x0f000000 };

/* Force a gain on both chains. The analog clamp first, on both A-die ports (port 1 chain 0, port 0 chain 1): with
 * chain 0 CSD +0x124 cleared (no zero runs) the PHY applies no gain update, so chain 1 only follows its clamp */
static void sdr_gain_force(struct mt7921_sdr *s, u32 lna, u32 lpf, u32 dig)
{
	u32 v[4] = { 3 | lna << 8 | lpf << 12 | lna << 16 | lpf << 20, (dig & 63) << 24, 0x80000000 | lna << 20, 0 };
	int c, k;

	for (c = 0; c < 2; c++)
		sdr_rf_upd(s, c, 0x768, 0xff800000, 0x80000000 | lna << 27 | lpf << 23);
	for (c = 0; c < 2; c++)
		for (k = 1; k < 5; k++)		/* +0x108, +0x150, +0xd0, then +0xc4 last */
			sdr_phy_upd(s, 0x83000000 + (c << 16) + sdr_gain_off[k % 4], sdr_gain_mask[k % 4], v[k % 4]);
}

/* G: checked by the caller, before it stops a stream */
int sdr_rf_gain(struct mt7921_sdr *s, const struct mt7921_sdr_gain *g)
{
	int c, k;

	s->err = 0;
	/* AGC's own values, saved once before the first force, are what "auto" restores */
	for (c = 0; c < 2 && !s->gain_saved; c++)
		for (k = 0; k < 4; k++)
			s->gain_base[c][k] = sdr_mcu_op(s, 0x83000000 + (c << 16) + sdr_gain_off[k], 0, 0);
	if (s->err)
		return -EIO;
	s->gain_saved = true;
	/* In some SDR sessions a change of only some bits of the digital gain is now and then not taken over, though
	 * +0x108 reads the new value (FINDINGS "One chain 10 or 16 dB too high"). So force one with other bits first:
	 * all six inverted, or for auto 0x26, which differs enough from the AGC's 16 and 10 */
	if (g->manual) {
		sdr_gain_force(s, g->lna, g->lpf, ~g->digital);
		sdr_gain_force(s, g->lna, g->lpf, g->digital);
	} else {
		sdr_gain_force(s, 0, 0, 0x26);
		for (c = 0; c < 2; c++)
			for (k = 0; k < 4; k++) {
				int i = (k + c) % 4;	/* +0xc4 first on chain 0, last on chain 1: other orders missed at times */

				sdr_phy_upd(s, 0x83000000 + (c << 16) + sdr_gain_off[i], sdr_gain_mask[i],
					    s->gain_base[c][i] & sdr_gain_mask[i]);
			}
		for (c = 0; c < 2; c++)		/* release the clamps last */
			sdr_rf_upd(s, c, 0x768, 0xff800000, 0);
	}
	dev_info(s->dev->mt76.dev, "sdr: gain %s lna %u lpf %u digital %d (err %d)\n",
		 g->manual ? "manual" : "auto", g->lna, g->lpf, g->digital, s->err);
	return s->err ? -EIO : 0;
}
