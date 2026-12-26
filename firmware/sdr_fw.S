/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 unstablerobotgf */
/* Portions Copyright (c) 2026 Luigi C. (BirriaSDR) */
/* MT7922 SDR program: runs on the WF MCU (NDS32) in place of the vendor firmware.
 * (Or on the MT7921's MT7961, with MT7961 defined: other ROM addresses, the same registers.)
 * Downloaded to ILM (build_fw.py CHIPS) by the unpatched ROM; talks to the host through a SYSRAM mailbox.
 *
 * Commands (host writes MB_CMD, waits for MB_DONE to increment):
 *   1 OPS     apply up to 20 {addr, clear, set} read-modify-writes; clear == set == 0 reads only
 *   2 STREAM  run ICAP circularly and DMA 8 KiB of samples per MCU event until 'STOP'
 *   8 DPLAY   feed the TX tone's DC word (0x8308fc08) with ready I/Q words from a ring in data RAM (RING_D) that the host
 *             fills through the download agent, until the count, the deadline (at most 8 s) or an empty ring; then TX off
 *             by itself: null word, tone and tone path off, then the list in MB_OPS as command 1 does it, which must end with
 *             the RST_CTRL pulse (FINDINGS "TX"). The host starts the tone first
 *             (owner-approved TX tests only). 3..7 were experiments (DAC, PLAY, PROBE, BENCH, COPY; last in faf3024).
 */
.equ MAILBOX, 0x00407c00      /* SYSRAM; host BAR0 + 0x87c00 */
.equ BOOT_MAGIC, 0x41495242
.equ RESPONSE_XOR, 0xb1771a5d
.equ TIMER, 0x89020068        /* free-running 1 MHz counter */
.equ ICAP_GRANT, 0x88009004   /* [27:24] = 0xf hands SYSRAM's bus to ICAP */
.equ ICAP_CR0, 0x80021090
.equ ICAP_CR9, 0x800210b4     /* producer cursor, ring units (4 B) */
.equ RING_MCU, 0xe0200000     /* ICAP ring, 256 KiB, MCU view */
/* PHY_POWER_ON: ROM function, WF PHY power-on, no arguments. ICAP_HOOK0/1: pointers to the ROM functions the vendor calls
 * around a grant change; ICAP_BUSY: to the ROM's ICAP status function, 0 = idle (sdr_chips[] has the pointers too) */
.ifdef MT7961
.equ PHY_POWER_ON, 0x00837142 /* from BirriaSDR */
.equ ICAP_HOOK0, 0x00822fe4   /* these three from the vendor firmware's grant code */
.equ ICAP_HOOK1, 0x00822fe8
.equ ICAP_BUSY, 0x00823014
.else
.equ PHY_POWER_ON, 0x00836eae
.equ ICAP_HOOK0, 0x00821b4c
.equ ICAP_HOOK1, 0x00821b50
.equ ICAP_BUSY, 0x00821b7c
.endif
.equ DMA_ERR, 0x54000110      /* MCU DMA0 (device side of WFDMA PCIE0) */
.equ DMA_INT_MASK, 0x54000204
.equ DMA_GLO_CFG, 0x54000208
.equ DMA_RST_IDX, 0x5400020c
.equ DMA_TX0, 0x54000300      /* +0 base, +4 count, +8 CPU index, +12 DMA index */
.equ STOPREG, 0x54000120      /* MT_WFDMA_DUMMY_CR: host-writable, readable under the grant */
.equ STOPMAGIC, 0x53544f50    /* 'STOP' */
.equ DRING, 0x02042000        /* TX0 descriptors, data RAM (SYSRAM is gone under the grant) */
.equ DHDR, 0x02042100         /* one 64-byte event header per descriptor */
.equ SVARS, 0x02043000        /* stream variables, see below */
.equ DCOUNT, 4
.equ PKT, 0x2000              /* 8 KiB payload = 2048 ring units */
.equ TONE_CTL, 0x8308fc00     /* TX tone generator: on, GO */
.equ TONE_DC, 0x8308fc08      /* DC I/Q word: I [11:0], Q [27:16], 12-bit two's complement */
.equ TONE_EN0, 0x8308fc20     /* tone path enable, chain 0 / 1 */
.equ TONE_EN1, 0x8309fc20
.equ RST_CTRL, 0x83080014     /* 0x38048 then 0 turns the TX path off (FINDINGS "TX") */
.equ DVARS, 0x02043100        /* DPLAY variables: +4 null I, +8 null Q, +16 start (cycles), +20 max (cycles), +28 late16, +32 worst,
                               * +36 TIMER start, +68 count, +72 the lap's tag, +76 tag bit, +80 / +84 blocks to the next re-arm,
                               * +88 / +92 endless: samples and cycles added to count and start at every block, else 0 */
.equ DAC_MAXUS, 0x007a1200    /* 8 s: the program's own cap on one DPLAY */
.equ RING_D, 0x02044000       /* DPLAY ring in data RAM, filled by the host through the PDA: 24576 words, on the MT7921 20480 */
.ifdef MT7961
.equ RING_D_END, 0x02058000   /* its data RAM ends here (2026-12-25: what is written beyond is lost) */
.else
.equ RING_D_END, 0x0205c000
.endif
.equ TX_ARM, 0x830ad4d0       /* +0, +8: back to 01010101 and on again restarts a TX path that went off by itself */
.equ TX_ARM_ON, 0x111f1f01
.equ DP_NOPS, 40               /* DPLAY: the longest wait to the cycle, in cycles */
.equ DP_LEAD, -2              /* cycles that dp_run takes more than dp_sample from the deadline to the store (measured) */
.equ DP_TAG, 0x4000            /* DPLAY: spare bit of a ring word, set by the host on odd laps */

/* Mailbox offsets (driver/sdr_internal.h keeps the same names) */
.equ MB_MAGIC, 0x00
.equ MB_NONCE, 0x04
.equ MB_RESPONSE, 0x08
.equ MB_STATE, 0x1c           /* 0x10 powering on, 1 ready */
.equ MB_LOOPS, 0x34
.equ MB_CMD, 0x3c
.equ MB_POWER_ON, 0x4c
.equ MB_DONE, 0x54
.equ MB_CANARY, 0xbc          /* host-only; the program never touches it */
.equ MB_OPS, 0x100            /* 20 B each: addr, clear, set, after, before; addr 0 ends. Commands 1 and 8 */
.equ MB_PHASE, 0x2a0          /* op index being applied, 0xfd while streaming */
.equ MB_HOOKS, 0x2b8
.equ MB_LIMIT, 0x320
.equ MB_GUARD, 0x324
.equ MB_RESULT, 0x340
.equ MB_DAC, 0x360            /* DPLAY, host: +0 blocks between re-arms (0: never), +8 null I, +12 null Q, +16 period (1/256 cycle),
                               * +20 count, +24 max us, +28 / +52 endless: 4096 and the cycles of 4096 samples (else 0, 0),
                               * +44 tag bit (0: repeat one ring); program: +32 played, +36 elapsed us, +40 end
                               * (1 count, 3 deadline, 4 ring empty, 5 no cycle counter), +48 played so far (every block),
                               * +60 samples 16+ cycles late, +84 host: the arm word's cycle, +64 worst lateness (1/256 cycle), +76 sum of the words played */

/* SVARS: +0 produced units, +4 last CR9, +8 consumed units, +12 last poll time, +16 max poll
 * gap us, +20 max backlog, +24 gaps, +28 limit, +32 guard us, +36 nonce, +40 end state,
 * +44 epoch seq, +48 start time, +52 release poll start, +56 grant held, +60 saved seq, +64 hooks */

    .section .text.entry,"ax"
    .global _start
    .type _start, @function
    .macro load32 reg,value
    sethi \reg, (\value >> 12)
    ori \reg, \reg, (\value & 0xfff)
    .endm

    /* Vendor grant wrapper (WM 0x96c5b0): *(0x821b4c)(en), *(0x821b50)(en). Clobbers r0-r5. */
    .macro vendor_hooks en
    lwi $r0, [$r8 + 64]
    beqz $r0, .Lskip\@
    load32 $r2, ICAP_HOOK0
    lwi $r2, [$r2]
    movi $r0, \en
    jral5 $r2
    load32 $r2, ICAP_HOOK1
    lwi $r2, [$r2]
    movi $r0, \en
    jral5 $r2
.Lskip\@:
    .endm

    /* DPLAY, one sample. The registers are at dplay. A sample goes out a fixed time after its deadline. */
    /* The word (r2) and how long to wait for its deadline (r1, 1/256 cycle), in an order that waits for no load */
    .macro dp_fetch
    lwi.bi $r2, [$r3], 4
    mfsr $r1, $PFMC0
    bitci $r2, $r2, DP_TAG
    sub_slli $r1, $r5, $r1, 8
    add $lp, $lp, $r2
    .endm
    /* Between pieces of the block's work: looks at the counter every ~4 cycles, so up to that much late. Leaves r0 and r4 alone.
     * r7: the worst lateness (negative) */
    .macro dp_sample
    dp_fetch
    bgtz $r1, .Lwait\@
.Lgo\@:
    swi $r2, [$r9]
    add $r5, $r5, $r10
    min $r7, $r7, $r1
    .subsection 1
.Lwait\@:
    mfsr $r1, $PFMC0
    sub_slli $r1, $r5, $r1, 8
    bgtz $r1, .Lwait\@
    j .Lgo\@
    .previous
    .endm
    /* r3 up to r4 (at least one), to the cycle: the wait is a jump into a row of nops, one cycle each. fp: the store after them.
     * Never more than a period to wait here, as the sample before went out after its own deadline; FAR 0 is for periods of at most
     * DP_NOPS cycles, FAR 1 first waits until it is that near. So the jump stays in the row, as long as the wait doesn't wrap, 65 ms late:
     * every block starts with a check for half of that. r15: samples 16 cycles late or more. */
    .macro dp_run far, out
    .align 3
.Lrun\@:
    dp_fetch
    .if \far
.Lfar\@:
    sltsi $r0, $r1, (DP_NOPS << 8)
    bnez $r0, .Lnear\@
    mfsr $r1, $PFMC0
    sub_slli $r1, $r5, $r1, 8
    j .Lfar\@
.Lnear\@:
    mfsr $r1, $PFMC0              /* once more, and as many instructions as after dp_fetch's: from its last look at the counter to the
                                   * store each row takes the same time, or TX_ARM_ON's place wouldn't fit both */
    nop
    sub_slli $r1, $r5, $r1, 8
    nop
    .endif
    add $r5, $r5, $r10
    blez $r1, .Llate\@
    srli $r1, $r1, 8
    sub_slli $r1, $fp, $r1, 2
    ret $r1                       /* not jr: that is 2 cycles faster whenever it goes where it went last */
    .align 3
    .rept DP_NOPS
    nop
    .endr
dp_store\far:
    swi $r2, [$r9]
    bne $r3, $r4, .Lrun\@
    j \out
.Llate\@:
    swi $r2, [$r9]
    min $r7, $r7, $r1
    sltsi $r1, $r1, -4095
    add $r15, $r15, $r1
    bne $r3, $r4, .Lrun\@
    j \out
    .endm
    /* Credit CR9 progress (mod 65536) to produced units, track the poll gap and the backlog
     * against consumed units; jump to stream_gap if either would let ICAP lap the DMA. r0, r1, r3. */
    .macro observe_source
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 12]
    swi $r0, [$r8 + 12]
    sub $r1, $r0, $r1
    lwi $r3, [$r8 + 16]
    slt $r3, $r3, $r1
    beqz $r3, .Lo1\@
    swi $r1, [$r8 + 16]
.Lo1\@:
    lwi $r3, [$r8 + 32]
    slt $r3, $r1, $r3
    beqz $r3, stream_gap
    load32 $r0, ICAP_CR9
    lwi $r0, [$r0]
    zeh33 $r0, $r0
    lwi $r1, [$r8 + 4]
    swi $r0, [$r8 + 4]
    sub $r1, $r0, $r1
    zeh33 $r1, $r1
    lwi $r0, [$r8 + 0]
    add $r0, $r0, $r1
    swi $r0, [$r8 + 0]
    lwi $r1, [$r8 + 8]
    sub $r0, $r0, $r1
    lwi $r3, [$r8 + 20]
    slt $r3, $r3, $r0
    beqz $r3, .Lo2\@
    swi $r0, [$r8 + 20]
.Lo2\@:
    movi $r3, 61440           /* 60 Ki units: 4 Ki short of the 64 Ki-unit ring */
    slt $r3, $r0, $r3
    beqz $r3, stream_gap
    .endm

_start:
    load32 $fp, MAILBOX
    lwi $r0, [$fp + MB_NONCE]
    load32 $r1, RESPONSE_XOR
    xor $r0, $r0, $r1
    swi $r0, [$fp + MB_RESPONSE]
    movi $r0, 0x10
    swi $r0, [$fp + MB_STATE]
    dsb
    load32 $r2, PHY_POWER_ON
    jral5 $r2
    swi $r0, [$fp + MB_POWER_ON]
    mfsr $r1, $MSC_CFG
    andi $r1, $r1, 4
    movi $r0, 1
    beqz $r1, 1f
    mtsr $r0, $PFM_CTL        /* the cycle counter, started here only: the arm word and DPLAY count on the same one */
    isb
1:
    swi $r0, [$fp + MB_STATE]
    dsb
    load32 $r0, BOOT_MAGIC
    swi $r0, [$fp + MB_MAGIC]
    dsb
    movi $r3, 0
wait_cmd:
    addi $r3, $r3, 1
    swi $r3, [$fp + MB_LOOPS]
    lwi $r0, [$fp + MB_CMD]
    beqz $r0, wait_cmd
    movi $r1, 0
    swi $r1, [$fp + MB_CMD]
    movi $r1, 1
    beq $r0, $r1, ops
    movi $r1, 2
    beq $r0, $r1, stream
    movi $r1, 8
    beq $r0, $r1, dplay
    j wait_cmd

command_done:
    lwi $r0, [$fp + MB_DONE]
    addi $r0, $r0, 1
    dsb
    swi $r0, [$fp + MB_DONE]
    j wait_cmd

    /* Command 1: each op is announced in MB_PHASE first, so a bus hang names its address. */
ops:
    addi $r1, $fp, MB_OPS
    movi $r4, 0
1:
    lwi $r2, [$r1 + 0]
    beqz $r2, command_done
    swi $r4, [$fp + MB_PHASE]
    dsb
    lwi $r3, [$r2]
    swi $r3, [$r1 + 16]       /* before */
    lwi $r0, [$r1 + 4]
    lwi $r5, [$r1 + 8]
    or $r10, $r0, $r5
    beqz $r10, 2f             /* pure read */
    bitc $r3, $r3, $r0
    or $r3, $r3, $r5
    /* The word that arms the TX path seems to start a clock in the PHY at half the bus rate, and DPLAY's stores have to fall on the right
     * one of its two edges. So this store has its place too: the host's cycle (MB_DAC + 84) of the counter modulo 8, against DPLAY's
     * first deadline at 0. It helps at periods of a multiple of 8 cycles (measured at 24, 48 and 96): others walk through all places. An
     * instruction more or less between the last mfsr and the ret, here or in either row of dp_run, moves the samples' own cycle: then measure
     * tx_arm again. */
    load32 $r0, TX_ARM
    bne $r2, $r0, op_store
    load32 $r0, TX_ARM_ON
    bne $r3, $r0, op_store
    lwi $r5, [$fp + MB_DAC + 84]
    sethi $r0, hi20(op_store)
    ori $r0, $r0, lo12(op_store)
    dsb
    mfsr $r10, $PFMC0
    sub $r5, $r5, $r10
    andi $r5, $r5, 7
    slli $r5, $r5, 2
    sub $r5, $r0, $r5
    ret $r5                   /* so many of these nops */
    .align 3
    .rept 7
    nop
    .endr
op_store:
    swi $r3, [$r2]
    dsb
    load32 $r0, RST_CTRL      /* its pulse: hold each value, at least 60 us at 2 cycles a turn and 128 MHz */
    bne $r2, $r0, 2f
    movi $r0, 4000
3:
    addi $r0, $r0, -1
    bnez $r0, 3b
2:
    lwi $r3, [$r2]
    swi $r3, [$r1 + 12]       /* after */
    addi $r1, $r1, 20
    addi $r4, $r4, 1
    j 1b

    /* Command 2: one grant for the whole stream. ICAP runs circularly; one 8 KiB descriptor at a
     * time DMAs straight from the ring to the host as an 0xed/0xf5 event (header +8 gaps,
     * +12 epoch, +36 seq, +40 nonce). Ends on 'STOP' in STOPREG or at the packet limit. */
stream:
    load32 $r8, SVARS
    load32 $r6, DMA_TX0
    load32 $r9, DRING
    load32 $r10, TIMER
    lwi $r0, [$fp + MB_LIMIT]
    swi $r0, [$r8 + 28]
    lwi $r0, [$fp + MB_GUARD]
    swi $r0, [$r8 + 32]
    lwi $r0, [$fp + MB_NONCE]
    swi $r0, [$r8 + 36]
    lwi $r0, [$fp + MB_HOOKS]
    swi $r0, [$r8 + 64]
    movi $r0, 0
    swi $r0, [$r8 + 16]
    swi $r0, [$r8 + 20]
    swi $r0, [$r8 + 24]
    swi $r0, [$r8 + 40]
    swi $r0, [$r8 + 56]
    movi $r4, 0
    movi $r5, 0
    movi $r0, 0xfd
    swi $r0, [$fp + MB_PHASE]
    dsb
    /* Take TX0 only if the engine is idle (GLO_CFG busy bits 1, 3); TX on, RX off, no IRQs. */
    lwi $r0, [$r6 + (DMA_GLO_CFG - DMA_TX0)]
    andi $r1, $r0, 10
    beqz $r1, 40f
    movi $r0, 6
    swi $r0, [$r8 + 40]
    j stream_publish
40:
    bitci $r0, $r0, 5
    bclr $r0, $r0, 30
    swi $r0, [$r6 + (DMA_GLO_CFG - DMA_TX0)]
    movi $r0, 0
    swi $r0, [$r6 + (DMA_INT_MASK - DMA_TX0)]
    addi $r1, $r9, 0
    movi $r2, (DCOUNT * 4)
41:
    swi.bi $r0, [$r1], 4
    addi $r2, $r2, -1
    bnez $r2, 41b
    addi $r1, $r9, (DHDR - DRING)
    movi $r2, (DCOUNT * 16)
42:
    swi.bi $r0, [$r1], 4
    addi $r2, $r2, -1
    bnez $r2, 42b
    /* Event headers: connac2 MCU RXD fields the host's MCU event path accepts. */
    addi $r1, $r9, (DHDR - DRING)
    movi $r2, DCOUNT
43:
    load32 $r0, (0x3800002c + PKT)
    swi $r0, [$r1 + 0]
    load32 $r0, (0x38000014 + PKT)
    swi $r0, [$r1 + 24]
    movi $r0, 0xed
    swi $r0, [$r1 + 28]
    movi $r0, 0xf5
    swi $r0, [$r1 + 32]
    lwi $r0, [$r8 + 36]
    swi $r0, [$r1 + 40]
    addi $r1, $r1, 64
    addi $r2, $r2, -1
    bnez $r2, 43b
    dsb
    swi $r9, [$r6 + 0]
    movi $r0, DCOUNT
    swi $r0, [$r6 + 4]
    movi $r0, 1
    swi $r0, [$r6 + (DMA_RST_IDX - DMA_TX0)]
    movi $r0, 0
    swi $r0, [$r6 + 8]
    lwi $r0, [$r6 + (DMA_GLO_CFG - DMA_TX0)]
    ori $r0, $r0, 1
    swi $r0, [$r6 + (DMA_GLO_CFG - DMA_TX0)]
    dsb
    /* The grant, once. Nothing below touches SYSRAM until it is released. */
    vendor_hooks 1
    load32 $r1, ICAP_GRANT
    lwi $r0, [$r1]
    sethi $r2, 0xf000         /* 0x0f000000 */
    or $r0, $r0, $r2
    swi $r0, [$r1]
    dsb
    movi $r0, 1
    swi $r0, [$r8 + 56]
    lwi $r0, [$r10]
    swi $r0, [$r8 + 48]
    movi $r4, 0               /* sequence */
    movi $r5, 0               /* descriptor index */
stream_epoch:
    swi $r4, [$r8 + 44]
    load32 $r1, ICAP_CR0
    movi $r0, 0x4f1           /* armed, cursor reset */
    swi $r0, [$r1]
    dsb
    movi $r0, 0x24f3          /* capture */
    swi $r0, [$r1]
    /* CR9 holds the previous end until the writer restarts: wait for it to come back low. */
    lwi $r3, [$r10]
44:
    load32 $r1, ICAP_CR9
    lwi $r0, [$r1]
    zeh33 $r0, $r0
    movi $r2, 0x1000
    slt $r2, $r0, $r2
    bnez $r2, 45f
    lwi $r1, [$r10]
    sub $r1, $r1, $r3
    movi $r2, 10000
    slt $r1, $r1, $r2
    bnez $r1, 44b
    movi $r0, 10
    swi $r0, [$r8 + 40]
    j stream_drain
45:
    swi $r0, [$r8 + 4]
    swi $r0, [$r8 + 0]
    movi $r1, 0
    swi $r1, [$r8 + 8]
    lwi $r1, [$r10]
    swi $r1, [$r8 + 12]
stream_packet:
    load32 $r2, 100000000
46:
    observe_source
    lwi $r0, [$r6 + 12]
    beq $r0, $r5, 47f         /* previous descriptor done */
    addi $r2, $r2, -1
    bnez $r2, 46b
    movi $r0, 4
    swi $r0, [$r8 + 40]
    j stream_release
47:
    lwi $r0, [$r8 + 44]
    sub $r0, $r4, $r0
    slli $r0, $r0, 11
    swi $r0, [$r8 + 8]
    load32 $r1, STOPREG
    lwi $r0, [$r1]
    load32 $r1, STOPMAGIC
    bne $r0, $r1, 48f
    movi $r0, 1
    swi $r0, [$r8 + 40]
    j stream_drain
48:
    lwi $r0, [$r8 + 28]
    beqz $r0, 49f
    bne $r4, $r0, 49f
    movi $r0, 2
    swi $r0, [$r8 + 40]
    j stream_drain
49:
    load32 $r2, 10000000
50:
    observe_source            /* leaves the backlog in r0 */
    movi $r3, 2048
    slt $r3, $r0, $r3
    beqz $r3, 51f             /* a full packet is ready */
    addi $r2, $r2, -1
    bnez $r2, 50b
    movi $r0, 10
    swi $r0, [$r8 + 40]
    j stream_drain
51:
    slli $r0, $r5, 6
    addi $r1, $r9, (DHDR - DRING)
    add $r1, $r1, $r0
    swi $r4, [$r1 + 36]
    lwi $r0, [$r8 + 24]
    swi $r0, [$r1 + 8]
    lwi $r0, [$r8 + 44]
    swi $r0, [$r1 + 12]
    sub $r0, $r4, $r0
    andi $r0, $r0, 31
    slli $r0, $r0, 13
    load32 $r3, RING_MCU
    add $r3, $r3, $r0         /* payload: 8 KiB block (seq - epoch) % 32 of the ring */
    slli $r0, $r5, 4
    add $r0, $r9, $r0
    swi $r1, [$r0 + 0]
    swi $r3, [$r0 + 8]
    movi $r2, 0
    swi $r2, [$r0 + 12]
    load32 $r2, ((44 << 16) | (1 << 14) | (PKT + 4))   /* SDL0 44, LS1, SDL1 PKT + 4 */
    swi $r2, [$r0 + 4]
    dsb
    addi $r5, $r5, 1
    andi $r5, $r5, (DCOUNT - 1)
    swi $r5, [$r6 + 8]
    addi $r4, $r4, 1
    j stream_packet
stream_gap:
    /* Overrun or a too-long poll gap: drain, count it, restart the epoch at ring offset 0. */
    load32 $r2, 100000000
52:
    lwi $r0, [$r6 + 12]
    beq $r0, $r5, 53f
    addi $r2, $r2, -1
    bnez $r2, 52b
    movi $r0, 4
    swi $r0, [$r8 + 40]
    j stream_release
53:
    lwi $r0, [$r8 + 24]
    addi $r0, $r0, 1
    swi $r0, [$r8 + 24]
    j stream_epoch
stream_drain:
    load32 $r2, 100000000
54:
    lwi $r0, [$r6 + 12]
    beq $r0, $r5, stream_release
    addi $r2, $r2, -1
    bnez $r2, 54b
    movi $r0, 4
    swi $r0, [$r8 + 40]
stream_release:
    swi $r4, [$r8 + 60]       /* the ROM calls below clobber r0-r5 */
    load32 $r1, ICAP_CR0
    movi $r0, 0x4f1           /* vendor leaves ICAP at 0x401 (EN kept) when it releases */
    swi $r0, [$r1]
    dsb
    /* Release like the vendor: ROM status idle (up to 5 ms), hooks, then the grant. */
    lwi $r0, [$r8 + 64]
    beqz $r0, 56f
    lwi $r0, [$r10]
    swi $r0, [$r8 + 52]
55:
    load32 $r2, ICAP_BUSY
    lwi $r2, [$r2]
    jral5 $r2
    beqz $r0, 56f
    lwi $r1, [$r10]
    lwi $r2, [$r8 + 52]
    sub $r1, $r1, $r2
    movi $r2, 5000
    slt $r1, $r1, $r2
    bnez $r1, 55b
56:
    vendor_hooks 0
    load32 $r1, ICAP_GRANT
    lwi $r0, [$r1]
    sethi $r2, 0xf0fff
    ori $r2, $r2, 0xfff       /* 0xf0ffffff */
    and $r0, $r0, $r2
    swi $r0, [$r1]
    dsb
    lwi $r4, [$r8 + 60]
stream_publish:
    /* SYSRAM is back: seq, gaps, max backlog, max poll us, end state, DMA errors, us, units. */
    swi $r4, [$fp + MB_RESULT + 0]
    lwi $r0, [$r8 + 24]
    swi $r0, [$fp + MB_RESULT + 4]
    lwi $r0, [$r8 + 20]
    swi $r0, [$fp + MB_RESULT + 8]
    lwi $r0, [$r8 + 16]
    swi $r0, [$fp + MB_RESULT + 12]
    lwi $r0, [$r8 + 40]
    swi $r0, [$fp + MB_RESULT + 16]
    lwi $r0, [$r6 + (DMA_ERR - DMA_TX0)]
    swi $r0, [$fp + MB_RESULT + 20]
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 48]
    sub $r0, $r0, $r1
    swi $r0, [$fp + MB_RESULT + 24]
    lwi $r0, [$r8 + 0]
    swi $r0, [$fp + MB_RESULT + 28]
    j command_done

    /* Command 8: DPLAY. Samples are ready DC words in a data RAM ring, so reading them is free while the last DC
     * store is on the bus; the host fills the ring through the download agent;
     * a word's bit 14 is its lap's parity, so the program sees in data RAM whether the next words are there. Blocks of
     * 4096, a sixth of the ring (MT7921: a fifth). The block's work (pointer wrap, check, time limit, SYSRAM store of the played count) is
     * spread over its first DP_HEAD samples, no more than about five instructions between two, or they go out late: at 7.5 MS/s
     * a sample has 17 cycles. It loads nothing from SYSRAM: such a load waits behind the DC stores. The first 11 are played
     * before the check, so it asks for 16 words more than a block. A stop: the host stops feeding, or for a repeated ring tags it.
     * +44: the tag bit, or 0 to repeat one ring.
     * +28, +52: endless. Count and start move on with every block, so count never runs out and max us limits how far the
     * program may fall behind; it ends when the host stops feeding.
     * +0: blocks between two re-arms of the TX path (TX_ARM): now and then the PHY switches it off by itself.
     * Host: +8/+12 null, +16 period (1/256 cycle), +20 count, +24 max us. r2 sample, r3 ring pointer, r4 where dp_run ends,
     * r5 deadline, r6 left when the block began (after its work: when the next one begins), r7 worst lateness (negative),
     * r10 period, r15 samples 16+ cycles late, fp mailbox, in dp_run its store, lp sum of the words played (+76, the host checks it). */
    .equ DP_HEAD, 23
dplay:
    movi $r0, 0xf8
    swi $r0, [$fp + MB_PHASE]
    load32 $r8, DVARS
    load32 $r9, TONE_DC
    load32 $r10, TIMER
    movi $r2, 0
    swi $r2, [$r8 + 28]
    swi $r2, [$r8 + 32]
    swi $r2, [$fp + MB_DAC + 76]
    lwi $r0, [$fp + MB_DAC + 8]
    swi $r0, [$r8 + 4]
    lwi $r0, [$fp + MB_DAC + 12]
    swi $r0, [$r8 + 8]
    lwi $r0, [$r10]
    swi $r0, [$r8 + 36]
    lwi $r4, [$fp + MB_DAC + 20]
    swi $r4, [$r8 + 68]
    mfsr $r0, $MSC_CFG
    andi $r0, $r0, 4
    movi $r3, 5
    beqz $r0, dplay_end
    mfsr $r0, $PFMC0
    mfsr $r1, $PFMC0
    beq $r0, $r1, dplay_end   /* it stands still: the first wait would never end */
    movi $r3, 1
    beqz $r4, dplay_end
    move $r6, $r4
    lwi $r0, [$fp + MB_DAC + 24]
    load32 $r1, DAC_MAXUS
    slt $r2, $r1, $r0
    beqz $r2, 1f
    move $r0, $r1
1:
    slli $r0, $r0, 7
    swi $r0, [$r8 + 20]
    lwi $r10, [$fp + MB_DAC + 16]
    load32 $r3, RING_D_END        /* as if a lap were over: the first block wraps, and the tag becomes 0 */
    lwi $r0, [$fp + MB_DAC + 44]
    swi $r0, [$r8 + 72]           /* the tag of this lap's words */
    swi $r0, [$r8 + 76]
    lwi $r0, [$fp + MB_DAC + 0]   /* re-arm TX every so many blocks; 0: never */
    swi $r0, [$r8 + 80]
    swi $r0, [$r8 + 84]
    lwi $r0, [$fp + MB_DAC + 28]
    swi $r0, [$r8 + 88]
    lwi $r0, [$fp + MB_DAC + 52]
    swi $r0, [$r8 + 92]
    movi $r7, 0
    movi $r15, 0
    movi $lp, 0
    mfsr $r5, $PFMC0
    swi $r5, [$r8 + 16]
    addi $r5, $r5, 256
    srli $r5, $r5, 3              /* the first deadline at a multiple of 8 cycles: see TX_ARM_ON above */
    slli $r5, $r5, 11
dp_block:
    slti $r0, $r6, 32
    bnez $r0, dp_tail
    sethi $r0, (RING_D_END >> 12)
    bne $r3, $r0, 1f
    sethi $r3, (RING_D >> 12)
1:
    addi $r5, $r5, (DP_LEAD << 8) /* as late as in dp_run */
    dp_sample
    load32 $fp, MAILBOX
    sethi $r0, 0xc0000            /* 32.8 ms late: it won't catch up, and at 65 the wait would wrap. (Not caught: 65 ms lost inside one block) */
    dp_sample
    slts $r0, $r7, $r0
    addi $r4, $r6, -2
    bnez $r0, dp_deadline
    dp_sample
    sethi $r0, (RING_D >> 12)     /* a new lap: the other tag */
    addi $r0, $r0, 12
    sub $r0, $r0, $r3
    dp_sample
    lwi $r4, [$r8 + 76]
    beqz $r0, 1f
    movi $r4, 0
1:
    dp_sample
    lwi $r0, [$r8 + 72]
    xor $r4, $r4, $r0
    swi $r4, [$r8 + 72]
    dp_sample
    movi $r0, (4096 + 16)         /* the last word that must be there; 6 of this block are out */
    min $r0, $r0, $r6
    slli $r0, $r0, 2
    dp_sample
    add $r0, $r0, $r3
    addi $r0, $r0, -(4 * 7 + 4)
    dp_sample
    sethi $r1, (RING_D_END >> 12)
    slt $r1, $r0, $r1
    bnez $r1, 1f
    sethi $r1, ((RING_D_END - RING_D) >> 12)
    sub $r0, $r0, $r1
    dp_sample
    lwi $r1, [$r8 + 76]
    xor $r4, $r4, $r1
    dp_sample
    j 2f
1:
    dp_sample
    dp_sample
2:
    lwi $r0, [$r0]
    xor $r0, $r0, $r4
    andi $r0, $r0, DP_TAG
    dp_sample
    addi $r4, $r6, -11            /* left, if it ends here */
    bnez $r0, dp_underrun
    mfsr $r0, $PFMC0
    lwi $r4, [$r8 + 16]
    dp_sample
    sub $r0, $r0, $r4
    lwi $r4, [$r8 + 20]
    slt $r0, $r0, $r4
    dp_sample
    addi $r4, $r6, -13
    beqz $r0, dp_deadline
    lwi $r0, [$r8 + 68]
    sub $r0, $r0, $r6
    dp_sample
    swi $r0, [$fp + MB_DAC + 48]
    dp_sample
    lwi $r0, [$r8 + 16]           /* endless: the time limit moves on */
    lwi $r4, [$r8 + 92]
    add $r0, $r0, $r4
    dp_sample
    swi $r0, [$r8 + 16]
    lwi $r0, [$r8 + 88]           /* endless: so does the count; played = count - left stays right */
    lwi $r4, [$r8 + 68]
    dp_sample
    add $r6, $r6, $r0
    add $r4, $r4, $r0
    swi $r4, [$r8 + 68]
    dp_sample
    lwi $r0, [$r8 + 80]
    beqz $r0, 1f
    addi $r0, $r0, -1
    swi $r0, [$r8 + 80]
    bnez $r0, 1f
    lwi $r0, [$r8 + 84]
    swi $r0, [$r8 + 80]
    load32 $r1, TX_ARM
    load32 $r0, 0x01010101
    swi $r0, [$r1]
    swi $r0, [$r1 + 8]
    load32 $r0, 0x111f1f01
    swi $r0, [$r1]
    load32 $r0, 0x111f1f00
    swi $r0, [$r1 + 8]
1:
    dp_sample
    movi $r4, 4096
    min $r4, $r4, $r6
    sub $r6, $r6, $r4
    dp_sample
    slli $r4, $r4, 2
    add $r4, $r4, $r3
    addi $r4, $r4, -(4 * (DP_HEAD - 3))
    dp_sample
    load32 $r0, (DP_NOPS << 8)
    slt $r0, $r0, $r10
    dp_sample
    sethi $fp, hi20(dp_store0)
    ori $fp, $fp, lo12(dp_store0)
    dp_sample
    addi $r5, $r5, -(DP_LEAD << 8)
    bnez $r0, dp_go_far
    dp_run 0, dp_block
dp_go_far:
    sethi $fp, hi20(dp_store1)
    ori $fp, $fp, lo12(dp_store1)
    dp_run 1, dp_block
dp_tail:                          /* the last < 32 samples: everything at once */
    load32 $fp, MAILBOX
    move $r4, $r6
    movi $r0, 1
    beqz $r6, dp_exit
    sethi $r0, (RING_D_END >> 12)
    bne $r3, $r0, 1f
    sethi $r3, (RING_D >> 12)
    lwi $r0, [$r8 + 72]
    lwi $r1, [$r8 + 76]
    xor $r0, $r0, $r1
    swi $r0, [$r8 + 72]
1:
    slli $r0, $r6, 2
    add $r4, $r3, $r0
    lwi $r0, [$r4 + -4]
    lwi $r1, [$r8 + 72]
    xor $r0, $r0, $r1
    andi $r0, $r0, DP_TAG
    bnez $r0, dp_tail_empty
    movi $r6, 0
    j dp_go_far                   /* a play of < 32 samples starts here, 256 cycles before its first: too far for the row */
dp_tail_empty:
    move $r4, $r6
dp_underrun:
    movi $r0, 4
    j dp_exit
dp_deadline:
    movi $r0, 3
dp_exit:                          /* r0 the end, r4 left */
    move $r3, $r0
    subri $r7, $r7, 0
    swi $r7, [$r8 + 32]
    swi $r15, [$r8 + 28]
    swi $lp, [$fp + MB_DAC + 76]
    j dplay_end
dplay_end:
    /* TX off by the program itself, whatever the host does next: null word, tone off, then the host's list */
    load32 $r10, TIMER
    lwi $r0, [$r8 + 4]
    andi $r0, $r0, 0xfff
    lwi $r1, [$r8 + 8]
    andi $r1, $r1, 0xfff
    slli $r1, $r1, 16
    or $r0, $r0, $r1
    swi $r0, [$r9]
    movi $r0, 0
    load32 $r1, TONE_CTL
    swi $r0, [$r1]
    load32 $r1, TONE_EN0
    swi $r0, [$r1]
    load32 $r1, TONE_EN1
    swi $r0, [$r1]
    dsb
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 36]
    sub $r0, $r0, $r1
    swi $r0, [$fp + MB_DAC + 36]
    lwi $r0, [$r8 + 68]
    sub $r0, $r0, $r4
    swi $r0, [$fp + MB_DAC + 32]
    swi $r3, [$fp + MB_DAC + 40]
    lwi $r0, [$r8 + 28]
    swi $r0, [$fp + MB_DAC + 60]
    lwi $r0, [$r8 + 32]
    swi $r0, [$fp + MB_DAC + 64]
    j ops                         /* the host's list, which ends with the RST_CTRL pulse */
    .size _start, .-_start

