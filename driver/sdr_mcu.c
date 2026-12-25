// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* Copyright (C) 2021 MediaTek Inc. (boot sequence after mt7921e pci_mcu.c) */
/* MT7922 / MT7921 SDR mode: boot the SDR program from the ROM, mailbox commands, radio bring-up. */

#include <linux/delay.h>
#include <linux/random.h>
#include "sdr_internal.h"
#include "mcu.h"
#include "sdr_fw.h"

static struct mt7921_sdr sdr_instance;

static const struct sdr_chip sdr_chips[] = {
	{ "MT7922", 0x7922, false, 24576, 2048, 4, 1, 5850000, 7530000, SDR_ENTRY_MT7922, sdr_fw_mt7922, sizeof(sdr_fw_mt7922),
	  { 0x00821b4c, 0x00821b50, 0x00821b7c }, 0x79228a00 },
	{ "MT7921", 0x7961, true, 20480, 1024, 10, 4, 3950000, 5850000, SDR_ENTRY_MT7961, sdr_fw_mt7961, sizeof(sdr_fw_mt7961),
	  { 0x00822fe4, 0x00822fe8, 0x00823014 }, 0x79728a10 },
};

/* Issue one mailbox command and wait for the program to finish it. */
bool sdr_cmd(struct mt7921_sdr *s, u32 cmd, unsigned int ms)
{
	struct mt792x_dev *dev = s->dev;
	u32 mb = SDR_MAILBOX, done = mt76_rr(dev, mb + SDR_MB_DONE);
	unsigned long end = jiffies + msecs_to_jiffies(ms);
	unsigned int polls = 0;

	if (s->dead)
		return false;
	mt76_wr(dev, mb + SDR_MB_CMD, cmd);
	for (;;) {
		/* Under the ICAP grant a SYSRAM read returns a stale bus value; the canary,
		 * read last, vouches for the two reads before it. */
		u32 n = mt76_rr(dev, mb + SDR_MB_DONE), state = mt76_rr(dev, mb + SDR_MB_STATE);

		if (mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY) {
			if (n == done + 1)
				return true;
			if (state != 1)
				break;
		}
		if (time_after(jiffies, end))
			break;
		/* A command takes the program well under a millisecond: poll finely for ~5 ms,
		 * then every 10 ms as before (a GAIN is ~32 commands: at 10 ms each ~0.3 s). */
		if (polls++ < 150)
			usleep_range(20, 50);
		else
			msleep(10);
	}
	s->dead = true;
	dev_err(dev->mt76.dev, "sdr: command %u not done (state %#x, phase %#x, canary %s)\n",
		cmd, mt76_rr(dev, mb + SDR_MB_STATE), mt76_rr(dev, mb + SDR_MB_PHASE),
		mt76_rr(dev, mb + SDR_MB_CANARY) == SDR_CANARY ? "ok" : "lost");
	return false;
}

/* One read-modify-write by the MCU (0x83/0x88 space is not host-reachable); clear == set == 0 only reads. */
u32 sdr_mcu_op(struct mt7921_sdr *s, u32 addr, u32 clear, u32 set)
{
	u32 op = SDR_MAILBOX + SDR_MB_OPS;

	if (s->err)
		return 0;
	mt76_wr(s->dev, op, addr);
	mt76_wr(s->dev, op + 4, clear);
	mt76_wr(s->dev, op + 8, set);
	mt76_wr(s->dev, op + 20, 0);
	if (!sdr_cmd(s, SDR_CMD_OPS, 500)) {
		s->err = -EIO;
		return 0;
	}
	return mt76_rr(s->dev, op + 12);
}

/* A list of {addr, clear, set} in one command, every "before" noted for the undo log. */
int sdr_mcu_ops(struct mt7921_sdr *s, const u32 (*ops)[3], int n)
{
	u32 op = SDR_MAILBOX + SDR_MB_OPS;
	int i;

	if (WARN_ON(n > SDR_MAX_OPS) || s->err)
		return -EINVAL;
	for (i = 0; i < n; i++) {
		mt76_wr(s->dev, op + 20 * i, ops[i][0]);
		mt76_wr(s->dev, op + 20 * i + 4, ops[i][1]);
		mt76_wr(s->dev, op + 20 * i + 8, ops[i][2]);
	}
	mt76_wr(s->dev, op + 20 * i, 0);
	if (!sdr_cmd(s, SDR_CMD_OPS, 1000)) {
		s->err = -EIO;
		return s->err;
	}
	for (i = 0; i < n; i++) {
		u32 before = mt76_rr(s->dev, op + 20 * i + 16);

		sdr_undo_note(s, SDR_UNDO_MCU, 0, ops[i][0], before);
		dev_dbg(s->dev->mt76.dev, "sdr: op %08x &~%08x |%08x: %08x -> %08x\n",
			ops[i][0], ops[i][1], ops[i][2], before, mt76_rr(s->dev, op + 20 * i + 12));
	}
	return 0;
}

/* ICAP and digital front-end setup (BirriaSDR's capture configuration), ICAP left stopped.
 * The grant (0x88009004) is not here: the stream command holds it for the whole stream. */
static const u32 sdr_capture_ops[][3] = {
	{ 0x80021090, ~0u, 0xf1 },		/* ICAP CR0 */
	{ 0x80021098, ~0u, 0 },			/* CR2 ring start */
	{ 0x8002109c, ~0u, 0xfffc },		/* CR3 ring end: 256 KiB */
	{ 0x800210b8, 0xf0000, 0x9c000000 },	/* CR10, plain 32-bit words */
	{ 0x83080004, 0, 0x3840 },		/* chain 0 PHY clock gates */
	{ 0x83080008, 0, 0x3840 },
	{ 0x83090004, 0, 0x3840 },		/* chain 1 */
	{ 0x83090008, 0, 0x3840 },
	{ 0x830ad440, 0xff, 0x80000013 },	/* source: dense ADC samples */
	{ 0x830ad448, 0x0fffffff, 0x008c0400 },	/* tap 4 = chain 0, divider 3 = 40 MSps */
	{ 0x83000124, 0x0f000000, 0 },		/* chain 0 CSD [27:24] 0xf -> 0: no blanking at packet
						 * detect on tap 4 (FINDINGS "What blanks taps 4/5") */
	{ 0x830a1000, ~0u, 0x04090100 },
	{ 0x830a1004, 0xff, 0x10 },
	{ 0x830a1008, ~0u, 0 },
	{ 0x830a3008, 3 << 21, 0 },
	{ 0x820e3000, 0x200, 0x100 },		/* ARB_SCR: MAC receiver on, transmitter off */
	{ 0x80021090, ~0u, 0x4f1 },		/* stopped, cursor reset */
};

/* Chain 0's transmit filter, 17 taps at about 250 MHz: 1/4 on the two outer ones, 1/2 in the middle instead of 1 there (0x200).
 * Lowers the copies of what TX sends, every sample rate beside it, most around 15 MHz from the centre (FINDINGS "TX filter").
 * Not on the MT7921: not checked there. */
static const u32 sdr_txfilter_ops[][3] = {
	{ 0x8300d034, 0x07ff07ff, 0x80 },
	{ 0x8300d044, 0x7ff, 0x100 },
};

/* The ROM pointers the vendor calls around a grant change must still point into ROM. */
static bool sdr_rom_hooks_ok(struct mt7921_sdr *s)
{
	const u32 *ptrs = s->chip->rom_ptrs;
	u32 v[ARRAY_SIZE(s->chip->rom_ptrs)];
	int i;

	for (i = 0; i < ARRAY_SIZE(v); i++) {
		v[i] = sdr_mcu_op(s, ptrs[i], 0, 0);
		if (s->err || v[i] < 0x800000 || v[i] >= 0x840000) {
			dev_err(s->dev->mt76.dev, "sdr: ROM hook %08x -> %08x is not in ROM\n",
				ptrs[i], v[i]);
			return false;
		}
	}
	return true;
}

/* The width of the dip at the centre follows the AGC's LNA step (CSD +0x3ec [30:28]) at the last gain update before they
 * are shut (+0x124 [27:24]): 4 narrow, 2 and 3 wide (FINDINGS). Shut again at 2437 MHz, about 16 % of tries end on 4;
 * on a quiet 6 GHz channel all do, and about half keep it through the tune back. Chain 0 only (the single tap's); before the first
 * GAIN, while the AGC is in charge. Still not 4 after 10 tries: the dip may be wide, no error. */
static int sdr_dip_narrow(struct mt7921_sdr *s)
{
	u32 step;
	int k, ret;

	for (k = 0; ; k++) {
		msleep(100);		/* the last updates come late */
		step = sdr_mcu_op(s, 0x830003ec, 0, 0) >> 28 & 7;
		if (s->err || step == 4 || k == 10)
			break;
		ret = sdr_rf_tune(s, 6130000000ULL);
		if (ret)
			return ret;
		sdr_phy_upd(s, 0x83000124, 0x0f000000, 0x0f000000);
		msleep(20);
		sdr_phy_upd(s, 0x83000124, 0x0f000000, 0);
		ret = s->err ?: sdr_rf_tune(s, 2437000000ULL);	/* the tune clears err */
		if (ret)
			return ret;
	}
	dev_info(s->dev->mt76.dev, "sdr: LNA step %u kept after %d retries (err %d)\n", step, k, s->err);
	return s->err;
}

static int sdr_bringup(struct mt7921_sdr *s)
{
	struct device *d = s->dev->mt76.dev;
	u32 die = sdr_rf_rd(s, 5, 0x02c), xtal = sdr_rf_rd(s, 1, 0xe1c);
	int ret;

	if (s->err || die != s->chip->die || (xtal & 0x3ff) != SDR_XTAL_40M) {
		dev_err(d, "sdr: die %08x crystal trim %08x: not the verified 40 MHz %s, no writes\n",
			die, xtal, s->chip->name);
		return -ENODEV;
	}
	if (!sdr_rom_hooks_ok(s))
		return -ENODEV;
	mt76_wr(s->dev, SDR_MAILBOX + SDR_MB_HOOKS, 1);

	ret = sdr_mcu_ops(s, sdr_capture_ops, ARRAY_SIZE(sdr_capture_ops));
	if (!ret && !s->chip->mt7961)
		ret = sdr_mcu_ops(s, sdr_txfilter_ops, ARRAY_SIZE(sdr_txfilter_ops));
	if (!ret)
		ret = sdr_rf_stock_band(s);
	if (!ret)
		ret = sdr_rf_tune(s, 2437000000ULL);
	if (!ret && !s->chip->mt7961)		/* it works on a 6 GHz channel */
		ret = sdr_dip_narrow(s);
	if (!ret)
		ret = sdr_rf_rate(s, 40);
	if (!ret)
		ret = sdr_service_setup(s);
	if (ret) {
		dev_err(d, "sdr: bring-up failed (%d), restoring\n", ret);
		sdr_undo_restore(s);
	}
	return ret;
}

int mt7921e_sdr_boot(struct mt792x_dev *dev)
{
	struct {
		__le32 option;
		__le32 addr;
	} start = { .option = cpu_to_le32(FW_START_OVERRIDE) };
	struct mt7921_sdr *s = &sdr_instance;
	struct mt76_dev *mdev = &dev->mt76;
	const struct sdr_chip *chip = NULL;
	u32 mb = SDR_MAILBOX, nonce;
	int i, ret;

	if (s->up)
		return -EBUSY;
	for (i = 0; i < ARRAY_SIZE(sdr_chips); i++)
		if (sdr_chips[i].id == mt76_chip(mdev))
			chip = &sdr_chips[i];
	if (!chip) {
		dev_err(mdev->dev, "sdr: no program for chip %04x\n", mt76_chip(mdev));
		return -ENODEV;
	}
	memset(s, 0, sizeof(*s));
	s->dev = dev;
	s->chip = chip;
	start.addr = cpu_to_le32(chip->entry);
	mutex_init(&s->lock);

	mt76_connac_mcu_restart(mdev);
	if (!mt76_poll_msec(dev, MT_CONN_ON_MISC, MT_TOP_MISC_FW_STATE,
			    MT_TOP_MISC2_FW_PWR_ON, 1000))
		dev_warn(mdev->dev, "sdr: ROM not ready for download\n");

	/* A retained vendor ROM patch would still hook the ROM functions we call. */
	ret = mt76_connac_mcu_patch_sem_ctrl(mdev, true);
	if (ret != PATCH_NOT_DL_SEM_SUCCESS) {
		dev_err(mdev->dev, "sdr: ROM patch present or semaphore busy (%d)\n", ret);
		return -EBUSY;
	}
	ret = mt76_connac_mcu_patch_sem_ctrl(mdev, false);
	if (ret != PATCH_REL_SEM_SUCCESS) {
		dev_err(mdev->dev, "sdr: patch semaphore release = %d\n", ret);
		return -EBUSY;
	}

	/* Clear the mailbox, verifying each word: SYSRAM must be host-reachable before boot. */
	get_random_bytes(&nonce, sizeof(nonce));
	for (i = 0; i < 64; i++) {
		u32 want = i * 4 == SDR_MB_NONCE ? nonce :
			   i * 4 == SDR_MB_POWER_ON ? SDR_UNSET :
			   i * 4 == SDR_MB_CANARY ? SDR_CANARY : 0;

		mt76_wr(dev, mb + 4 * i, want);
		if (mt76_rr(dev, mb + 4 * i) != want) {
			dev_err(mdev->dev, "sdr: mailbox +%#x readback failed\n", 4 * i);
			return -EIO;
		}
	}

	ret = mt76_connac_mcu_init_download(mdev, chip->entry, chip->image_size,
					    DL_MODE_NEED_RSP);
	if (!ret)
		ret = mt76_mcu_send_firmware(mdev, MCU_CMD(FW_SCATTER), chip->image,
					     chip->image_size);
	if (ret) {
		dev_err(mdev->dev, "sdr: download = %d\n", ret);
		return ret;
	}
	msleep(10);
	dev_info(mdev->dev, "sdr: PDA %08x %08x, %u bytes to %08x\n",
		 mt76_rr(dev, SDR_PDA_STATUS), mt76_rr(dev, SDR_PDA_ERROR),
		 chip->image_size, chip->entry);

	mt7921_sdr_rx_state.nonce = nonce;
	/* The ROM jumps without an ACK, so don't wait for one. */
	mt76_mcu_send_msg(mdev, MCU_CMD(FW_START_REQ), &start, sizeof(start), false);
	for (i = 0; i < 300 && mt76_rr(dev, mb + SDR_MB_MAGIC) != SDR_BOOT_MAGIC; i++)
		msleep(10);

	if (mt76_rr(dev, mb + SDR_MB_MAGIC) != SDR_BOOT_MAGIC ||
	    mt76_rr(dev, mb + SDR_MB_RESPONSE) != (nonce ^ SDR_RESPONSE_XOR) ||
	    mt76_rr(dev, mb + SDR_MB_STATE) != 1) {
		dev_err(mdev->dev, "sdr: program did not start: magic %08x response %08x state %#x\n",
			mt76_rr(dev, mb + SDR_MB_MAGIC), mt76_rr(dev, mb + SDR_MB_RESPONSE),
			mt76_rr(dev, mb + SDR_MB_STATE));
		return -ENODEV;
	}
	dev_info(mdev->dev, "sdr: program running, PHY power-on returned %#x\n",
		 mt76_rr(dev, mb + SDR_MB_POWER_ON));

	return sdr_bringup(s);
}
