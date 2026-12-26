/* SPDX-License-Identifier: BSD-3-Clause-Clear */
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 / MT7921 SDR mode: state and helpers shared by sdr_mcu.c, sdr_rf.c and sdr_stream.c. */
#ifndef __MT7921_SDR_INTERNAL_H
#define __MT7921_SDR_INTERNAL_H

#include <linux/miscdevice.h>
#include <linux/mutex.h>
#include "mt7921.h"
#include "mt7921_sdr_ioctl.h"

/* Host-reachable addresses; mt76_rr/mt76_wr remap them into BAR0. */
#define SDR_PDA_STATUS		0x54000808	/* 0x25 after a complete download */
#define SDR_PDA_ERROR		0x54000814
#define SDR_RF_BRIDGE		0x7c004000	/* A-die SPI bridge; port 5 is TOP */

#define SDR_CANARY		0x5a17c0de	/* host-only mailbox word, see sdr_cmd() */
#define SDR_UNSET		0xa5a5a5a5
#define SDR_MAX_OPS		20
#define SDR_CMD_OPS		1
#define SDR_CMD_STREAM		2
#define SDR_CMD_DPLAY		8	/* owner-approved TX tests only: sdr_dplay(); 3..7 are gone */
#define SDR_DPLAY_RING		0x02044000	/* RING_D */
#define SDR_DPLAY_CHUNK		2048		/* most words per PDA arm; sdr_chip.arm divides it, and it and a block of 4096 divide sdr_chip.ring */

/* What differs between the chips; sdr_mcu.c has the list, mt7961 decides in the rest */
struct sdr_chip {
	const char *name;
	u16 id;				/* mt76_chip() */
	bool mt7961;			/* the MT7921: LO on port 0's second synthesizer, 80 MHz, no 6 GHz tables, transmits only with sdr_tx_mt7921 */
	u32 ring;			/* words in the DPLAY ring: RING_D to RING_D_END in sdr_fw.S */
	u32 arm;			/* words per refill of a stream. Small ones leave more in the ring when the feeder is held up, but take longer in all */
	u8 bus, bus_fast;		/* 0x81026004 [7:2]: 960 / (this + 2) MHz, as the vendor has it and with sdr_tx_fast */
	u32 tx_max, tx_max_fast;	/* samples/s the bus takes at either */
	u32 entry;			/* the program's load address */
	const u8 *image;
	u32 image_size;
	u32 rom_ptrs[3];		/* ICAP_HOOK0, ICAP_HOOK1, ICAP_BUSY of sdr_fw.S */
	u32 die;			/* identity gate: the A-die the tables were taken on, TOP 0x02c */
};

/* The other half of the gate: the crystal trim. */
#define SDR_XTAL_40M		0xd4		/* A-die port 1 0xe1c[9:0]; 0x113 = 52 MHz */

#define SDR_RING_SIZE		SZ_64M
#define SDR_UNDO_MAX		1024		/* ~460 stock overlay registers plus tuning and gain */

enum sdr_undo_kind { SDR_UNDO_RF, SDR_UNDO_MCU };	/* A-die bridge, or a program op */

struct sdr_undo {
	u8 kind, port;
	u32 addr, val;
};

struct sdr_band;

struct mt7921_sdr {
	struct mt792x_dev *dev;
	const struct sdr_chip *chip;
	const struct sdr_band *bands;	/* the chip's, sdr_rf_stock_band() */
	int nbands;
	int err;			/* first failure; every later register access is skipped */
	bool dead;			/* a command timed out: the program may still be busy, send it no more (sdr-down) */
	bool quiet;			/* no readback or log line per A-die write */

	struct sdr_undo undo[SDR_UNDO_MAX];	/* first "before" of every register written */
	int nundo;
	bool undo_full;

	u64 hz;
	int band;			/* index into bands[], -1 before the first tune */
	ktime_t tx_end;			/* of the last TX burst, 0: none */
	u32 tx_ahead;			/* write() lets the next samples in once no more than this wait; SDR_TXS_FIFO at every open */
	u32 tx_power;			/* tone power field, 0..SDR_TX_POWER_MAX; 0 at every open */
	struct mt7921_sdr_tx_null tx_null[2];	/* by band, MT7921_SDR_TX_NULL */
	u32 rate;
	u32 chain;			/* capture tap 4 + chain */
	bool gain_saved;
	u32 gain_base[2][4];		/* per chain: PHY +0xc4, +0x108, +0x150, +0xd0 */

	struct miscdevice misc;
	struct mutex lock;		/* serialises ioctls, open and shutdown */
	bool up, open, streaming;
	u32 done0;			/* MB_DONE when the stream command was issued */
};

/* sdr_mcu.c */
bool sdr_cmd(struct mt7921_sdr *s, u32 cmd, unsigned int ms);
u32 sdr_mcu_op(struct mt7921_sdr *s, u32 addr, u32 clear, u32 set);
int sdr_mcu_ops(struct mt7921_sdr *s, const u32 (*ops)[3], int n);

/* sdr_rf.c */
u32 sdr_rf_rd(struct mt7921_sdr *s, u8 port, u16 reg);
void sdr_rf_wr(struct mt7921_sdr *s, u8 port, u16 reg, u32 val);
void sdr_undo_note(struct mt7921_sdr *s, u8 kind, u8 port, u32 addr, u32 val);
void sdr_undo_restore(struct mt7921_sdr *s);
int sdr_rf_stock_band(struct mt7921_sdr *s);
void sdr_phy_upd(struct mt7921_sdr *s, u32 addr, u32 clear, u32 set);
int sdr_rf_band_of(struct mt7921_sdr *s, u64 hz);
int sdr_rf_tune(struct mt7921_sdr *s, u64 hz);
int sdr_rf_rate(struct mt7921_sdr *s, u32 rate);
int sdr_rf_gain(struct mt7921_sdr *s, const struct mt7921_sdr_gain *g);

/* sdr_stream.c */
int sdr_service_setup(struct mt7921_sdr *s);

#endif
