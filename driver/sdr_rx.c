// SPDX-License-Identifier: BSD-3-Clause-Clear
/* Copyright (c) 2026 unstablerobotgf */
/* MT7922 / MT7921 SDR mode: module parameter and the sample-event consumer (mt7921-common). */

#include <linux/module.h>
#include <linux/unaligned.h>
#include "mt7921.h"

bool mt7921_sdr;
module_param_named(sdr, mt7921_sdr, bool, 0444);
MODULE_PARM_DESC(sdr, "boot the SDR program instead of the vendor firmware (MT7922 or MT7921, PCIe only)");
EXPORT_SYMBOL_GPL(mt7921_sdr);

struct mt7921_sdr_rx mt7921_sdr_rx_state;
EXPORT_SYMBOL_GPL(mt7921_sdr_rx_state);

/* Consume a sample event into the ring; anything else goes back to the normal event path. */
bool mt7921_sdr_rx(struct sk_buff *skb)
{
	struct mt7921_sdr_rx *r = &mt7921_sdr_rx_state;
	struct mt76_connac2_mcu_rxd *rxd;
	u32 seq, gaps, head, off;
	u8 *ring;

	if (skb_linearize(skb) || skb->len < SDR_EVT_HDR)
		return false;
	rxd = (struct mt76_connac2_mcu_rxd *)skb->data;
	if (rxd->eid != SDR_EVT_EID || rxd->ext_eid != SDR_EVT_EXT_EID)
		return false;

	seq = get_unaligned_le32(skb->data + SDR_EVT_SEQ);
	r->packets++;
	if (skb->len != SDR_EVT_HDR + SDR_EVT_PAYLOAD + 4)
		r->bad_len++;
	if (get_unaligned_le32(skb->data + SDR_EVT_NONCE) != r->nonce)
		r->bad_nonce++;
	if (seq != r->next_seq)
		r->seq_gaps++;
	r->next_seq = seq + 1;
	gaps = get_unaligned_le32(skb->data + SDR_EVT_GAPS);
	r->dev_gaps = max(r->dev_gaps, gaps);

	head = r->ring_head;
	ring = READ_ONCE(r->ring);	/* shutdown clears it, then waits before freeing */
	/* whole payloads only, so each sits at a multiple of its size */
	if (!ring || skb->len < SDR_EVT_HDR + SDR_EVT_PAYLOAD ||
	    r->ring_size - (head - smp_load_acquire(&r->ring_tail)) < SDR_EVT_PAYLOAD) {
		r->ring_drops += SDR_EVT_PAYLOAD;
	} else {
		off = head & (r->ring_size - 1);
		memcpy(ring + off, skb->data + SDR_EVT_HDR, SDR_EVT_PAYLOAD);
		if (seq != r->ring_seq || gaps != r->ring_gaps)
			r->breaks++;	/* doesn't continue the payload stored before it */
		r->ring_seq = seq + 1;
		r->ring_gaps = gaps;
		r->ring_brk[off / SDR_EVT_PAYLOAD] = r->breaks;
		smp_store_release(&r->ring_head, head + SDR_EVT_PAYLOAD);
		wake_up_interruptible(&r->ring_wq);
	}
	dev_kfree_skb(skb);
	return true;
}
