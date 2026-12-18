/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 unstablerobotgf */
/* Portions Copyright (c) 2026 Luigi C. (BirriaSDR) */
/* MT7922 SDR program: runs on the WF MCU (NDS32) in place of the vendor firmware.
 * Downloaded to ILM 0x0091b000 by the unpatched ROM; talks to the host through a SYSRAM mailbox.
 *
 * Commands (host writes MB_CMD, waits for MB_DONE to increment):
 *   1 OPS     apply up to 20 {addr, clear, set} read-modify-writes; clear == set == 0 reads only
 *   2 STREAM  run ICAP circularly and DMA 8 KiB of samples per MCU event until 'STOP'
 *   3 DAC     write null + amp * exp(j phase) into the TX tone's DC word (0x8308fc08) per sample, paced by
 *             TIMER or free-running, until the count, the host's stop word or the deadline (at most 8 s);
 *             then TX off by itself: null word, tone and tone path off, RST_CTRL pulse (FINDINGS "TX").
 *             The host starts the tone first (owner-approved TX tests only).
 *   5 PROBE   read $CPU_VER, $PSW, $MSC_CFG; with MB_DAC+0 = 1 and the PFM option present (MSC_CFG bit 2), count
 *             cycles on $PFMC0 over 100000 us of TIMER. Results MB_RESULT +0..+16. MB_PHASE names the step.
 *   6 BENCH   cycles for MB_DAC+8 x 16 unrolled ops on the address at MB_DAC+0: op (+4) 0 store (+12 value),
 *             1 load, 2 store + dsb, 3 store + 8 ALU, 4 lmw x4 (16 words), 5 store + DLM load, 6 store + SYSRAM load; result MB_RESULT+0 (0: no cycle counter). Host-checked addresses only.
 *   8 DPLAY   PLAY from a ring in data RAM (RING_D) that the host fills through the download agent
 *   7 COPY    copy MB_DAC+4 words (<= 4096) from MB_DAC+0 into the PLAY ring for the host to read
 *   4 PLAY    like DAC, but each sample is a ready DC word from a 4096-word ring in SYSRAM (RING_SYS) that
 *             the host keeps filling; ends also on underrun. Same TX off at the end.
 */
.equ MAILBOX, 0x00407c00      /* SYSRAM; host BAR0 + 0x87c00 */
.equ BOOT_MAGIC, 0x41495242
.equ RESPONSE_XOR, 0xb1771a5d
.equ PHY_POWER_ON, 0x00836eae /* ROM: WF PHY power-on, no arguments */
.equ TIMER, 0x89020068        /* free-running 1 MHz counter */
.equ ICAP_GRANT, 0x88009004   /* [27:24] = 0xf hands SYSRAM's bus to ICAP */
.equ ICAP_CR0, 0x80021090
.equ ICAP_CR9, 0x800210b4     /* producer cursor, ring units (4 B) */
.equ RING_MCU, 0xe0200000     /* ICAP ring, 256 KiB, MCU view */
.equ ICAP_HOOK0, 0x00821b4c   /* ROM function pointers the vendor calls around a grant change */
.equ ICAP_HOOK1, 0x00821b50
.equ ICAP_BUSY, 0x00821b7c    /* ROM ICAP status function: 0 = idle */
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
.equ RST_TXOFF, 0x00038048
.equ DVARS, 0x02043100        /* DAC variables: +0 amp, +4 I0, +8 Q0, +12 period, +16 start (us or cycles), +20 max,
                               * +24 late resyncs (PLAY), +28 late16, +32 worst, +36 TIMER start (elapsed) */
.equ DAC_MAXUS, 0x007a1200    /* 8 s: the program's own cap on one DAC command */
.equ RING_D, 0x02044000       /* DPLAY ring: 24576 words of data RAM, filled by the host through the PDA */
.equ RING_D_END, 0x0205c000
.equ TX_ARM, 0x830ad4d0       /* +0, +8: back to 01010101 and on again restarts a TX path that went off by itself */
.equ DP_TAG, 0x4000            /* DPLAY: spare bit of a ring word, set by the host on odd laps */
.equ RING_SYS, 0x00403c00     /* PLAY ring: 4096 words, host BAR0 0x83c00 (SYSRAM found unused in SDR mode) */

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
.equ MB_OPS, 0x100            /* 20 B each: addr, clear, set, after, before; addr 0 ends */
.equ MB_PHASE, 0x2a0          /* op index being applied, 0xfd while streaming */
.equ MB_HOOKS, 0x2b8
.equ MB_LIMIT, 0x320
.equ MB_GUARD, 0x324
.equ MB_RESULT, 0x340
.equ MB_DAC, 0x360            /* host: +0 phase step (2^32 = one turn per sample), +4 amp (<= 2047), +8 I0,
                               * +12 Q0, +16 period (1/256 us; 0 = free-running), +20 count, +24 max us,
                               * +28 stop (nonzero ends it); program: +32 played, +36 elapsed us, +40 end
                               * (1 count, 2 stop, 3 deadline, 4 underrun, 5 no cycle counter); PLAY: +44 samples written (host),
                               * +48 samples played (program, every 64), +52 late resyncs, +68 interpolation (host: 0 none, 1 + log2 N, N <= 8); +56 clock (host: 0 TIMER,
                               * 1 cycle counter), +60 samples 16+ cycles late, +64 worst lateness (1/256 cycle) */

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

    /* Credit CR9 progress (mod 65536) to produced units, track the poll gap and the backlog
     * against consumed units; jump to stream_gap if either would let ICAP lap the DMA. r0, r1, r3. */
    /* DPLAY: one sample outside its loop (registers as there), r6 counted per sample */
    .macro dp_sample
    lwi.bi $r2, [$r3], 4
    bitci $r2, $r2, DP_TAG
    add $lp, $lp, $r2
.Lwait\@:
    mfsr $r1, $PFMC0
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, .Lwait\@
    swi $r2, [$r9]
    add $r5, $r5, $r10
    addi $r6, $r6, -1
    slti $r0, $r1, 4096
    add $r15, $r15, $r0
    slt $r0, $r7, $r1
    beqz $r0, .Lworst\@
    move $r7, $r1
.Lworst\@:
    .endm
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
    movi $r0, 1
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
    movi $r1, 3
    beq $r0, $r1, dac
    movi $r1, 4
    beq $r0, $r1, play
    movi $r1, 5
    beq $r0, $r1, probe
    movi $r1, 6
    beq $r0, $r1, bench
    movi $r1, 7
    beq $r0, $r1, copy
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
    swi $r3, [$r2]
    dsb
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

    /* Command 3: one sample per pass: cos/sin from a 256-entry Q15 table at phase [31:24], times amp,
     * plus the null (I0, Q0), into TONE_DC. Pacing keeps a 24.8 fixed-point deadline in 1/256 us against
     * TIMER << 8. Every 64 samples: the host's stop word and the deadline. r4 samples left, r5 next
     * deadline, r6 phase, r7 step, r8 DVARS, r9 TONE_DC, r10 TIMER, r15 table. */
dac:
    movi $r0, 0xfc
    swi $r0, [$fp + MB_PHASE]
    load32 $r8, DVARS
    load32 $r9, TONE_DC
    load32 $r10, TIMER
    sethi $r15, hi20(dac_cos)
    ori $r15, $r15, lo12(dac_cos)
    lwi $r0, [$fp + MB_DAC + 4]
    swi $r0, [$r8 + 0]
    lwi $r0, [$fp + MB_DAC + 8]
    swi $r0, [$r8 + 4]
    lwi $r0, [$fp + MB_DAC + 12]
    swi $r0, [$r8 + 8]
    lwi $r0, [$fp + MB_DAC + 16]
    swi $r0, [$r8 + 12]
    lwi $r0, [$fp + MB_DAC + 24]
    load32 $r1, DAC_MAXUS
    slt $r2, $r1, $r0
    beqz $r2, 1f
    move $r0, $r1
1:
    swi $r0, [$r8 + 20]
    movi $r0, 0
    swi $r0, [$r8 + 24]
    swi $r0, [$r8 + 28]
    swi $r0, [$r8 + 32]
    lwi $r7, [$fp + MB_DAC + 0]
    lwi $r4, [$fp + MB_DAC + 20]
    movi $r6, 0
    movi $r0, 0
    swi $r0, [$fp + MB_DAC + 56]
    lwi $r0, [$r10]
    swi $r0, [$r8 + 36]
    swi $r0, [$r8 + 16]
    slli $r5, $r0, 8
    movi $r3, 1
    beqz $r4, dac_end
dac_loop:
    srli $r1, $r6, 24
    slli $r2, $r1, 1
    add $r2, $r15, $r2
    lhsi $r0, [$r2 + 0]           /* cos */
    addi $r1, $r1, 192
    andi $r1, $r1, 255
    slli $r1, $r1, 1
    add $r1, $r15, $r1
    lhsi $r1, [$r1 + 0]           /* sin = cos(phase + 3/4 turn) */
    lwi $r2, [$r8 + 0]
    mul $r0, $r0, $r2
    mul $r1, $r1, $r2
    srai $r0, $r0, 15
    srai $r1, $r1, 15
    lwi $r2, [$r8 + 4]
    add $r0, $r0, $r2
    lwi $r2, [$r8 + 8]
    add $r1, $r1, $r2
    andi $r0, $r0, 0xfff
    andi $r1, $r1, 0xfff
    slli $r1, $r1, 16
    or $r0, $r0, $r1
    swi $r0, [$r9]
    add $r6, $r6, $r7
    addi $r4, $r4, -1
    movi $r3, 1
    beqz $r4, dac_end
    andi $r0, $r4, 63
    bnez $r0, 2f
    lwi $r0, [$fp + MB_DAC + 28]
    movi $r3, 2
    bnez $r0, dac_end
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    movi $r3, 3
    beqz $r0, dac_end
2:
    lwi $r0, [$r8 + 12]
    beqz $r0, dac_loop
    add $r5, $r5, $r0
3:
    lwi $r1, [$r10]
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, 3b
    j dac_loop
    /* Command 4: sample k is ring[k & 4095], a ready DC word. Before every 64th sample: publish k, read the host's
     * written count, stop word, deadline; fewer than 64 ready (and more than that still to play) is an underrun.
     * r4 samples left, r5 next deadline, r6 k, r7 ring, r8 DVARS, r9 TONE_DC, r10 TIMER, r15 written count. */
play:
    movi $r0, 0xfb
    swi $r0, [$fp + MB_PHASE]
    load32 $r8, DVARS
    load32 $r9, TONE_DC
    load32 $r10, TIMER
    load32 $r7, RING_SYS
    lwi $r0, [$fp + MB_DAC + 8]
    swi $r0, [$r8 + 4]
    lwi $r0, [$fp + MB_DAC + 12]
    swi $r0, [$r8 + 8]
    lwi $r0, [$fp + MB_DAC + 16]
    swi $r0, [$r8 + 12]
    lwi $r0, [$fp + MB_DAC + 24]
    load32 $r1, DAC_MAXUS
    slt $r2, $r1, $r0
    beqz $r2, 1f
    move $r0, $r1
1:
    swi $r0, [$r8 + 20]
    lwi $r4, [$fp + MB_DAC + 20]
    movi $r6, 0
    movi $r2, 0
    swi $r2, [$r8 + 24]
    swi $r2, [$r8 + 28]
    swi $r2, [$r8 + 32]
    lwi $r0, [$r10]
    swi $r0, [$r8 + 36]           /* TIMER start: elapsed is always reported from TIMER */
    lwi $r0, [$fp + MB_DAC + 56]
    bnez $r0, cplay
    lwi $r0, [$r10]
    swi $r0, [$r8 + 16]
    slli $r5, $r0, 8
    movi $r3, 1
    beqz $r4, dac_end
    lwi $r15, [$fp + MB_DAC + 44]
    j play_check
    /* Paced: wait, then the store is the first thing after the release; the every-64 check and the next
     * sample's load fill the slack after it. More than 16 us late: resync the deadline and count it. */
play_wait:
    lwi $r0, [$r8 + 12]
    beqz $r0, 5f
3:
    lwi $r1, [$r10]
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, 3b
5:
    swi $r2, [$r9]
    add $r5, $r5, $r0
    beqz $r0, 6f
    slti $r3, $r1, 4096
    bnez $r3, 6f
    add $r5, $r5, $r1
    lwi $r3, [$r8 + 24]
    addi $r3, $r3, 1
    swi $r3, [$r8 + 24]
6:
    addi $r6, $r6, 1
    addi $r4, $r4, -1
    movi $r3, 1
    beqz $r4, dac_end
    andi $r0, $r6, 63
    bnez $r0, play_load
play_check:
    swi $r6, [$fp + MB_DAC + 48]
    lwi $r15, [$fp + MB_DAC + 44]
    lwi $r0, [$fp + MB_DAC + 28]
    movi $r3, 2
    bnez $r0, dac_end
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    movi $r3, 3
    beqz $r0, dac_end
    sub $r0, $r15, $r6            /* ready */
    slti $r1, $r0, 64
    beqz $r1, play_load
    slt $r1, $r0, $r4             /* fewer than 64 ready and fewer than left: underrun */
    movi $r3, 4
    bnez $r1, dac_end
play_load:
    andi $r0, $r6, 0xfff
    slli $r0, $r0, 2
    add $r0, $r7, $r0
    lwi $r2, [$r0]
    j play_wait
    /* PLAY paced by the core's cycle counter ($PFMC0, 128 MHz, PROBE), MB_DAC+56 = 1: period in 1/256 cycle,
     * one instruction per poll instead of a 280 ns TIMER read. Samples released 16+ cycles late are counted
     * (+28) with the worst lateness in 1/256 cycle (+32); 2048+ cycles (16 us) late resyncs. End 5: no PFM. */
cplay:
    mfsr $r0, $MSC_CFG
    andi $r0, $r0, 4
    movi $r3, 5
    bnez $r0, 1f
    swi $r0, [$fp + MB_DAC + 56]  /* no PFM: dac_end must not read $PFMC0 */
    j dac_end
1:
    movi $r0, 1
    mtsr $r0, $PFM_CTL
    isb
    lwi $r0, [$r8 + 20]
    slli $r0, $r0, 7              /* max us -> cycles */
    swi $r0, [$r8 + 20]
    mfsr $r0, $PFMC0
    swi $r0, [$r8 + 16]
    slli $r5, $r0, 8
    movi $r3, 1
    beqz $r4, dac_end
    lwi $r15, [$fp + MB_DAC + 44]
    lwi $r0, [$fp + MB_DAC + 68]
    bnez $r0, pli
    j cplay_check
cplay_wait:
    lwi $r0, [$r8 + 12]
3:
    mfsr $r1, $PFMC0
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, 3b
    swi $r2, [$r9]
    add $r5, $r5, $r0
    slti $r3, $r1, 4096
    bnez $r3, 6f
    beqz $r6, 7f                  /* sample 0 waits on the start-up check: not counted */
    lwi $r3, [$r8 + 28]
    addi $r3, $r3, 1
    swi $r3, [$r8 + 28]
    lwi $r3, [$r8 + 32]
    slt $r0, $r3, $r1
    beqz $r0, 7f
    swi $r1, [$r8 + 32]
7:
    srli $r3, $r1, 19
    beqz $r3, 6f
    add $r5, $r5, $r1
    lwi $r3, [$r8 + 24]
    addi $r3, $r3, 1
    swi $r3, [$r8 + 24]
6:
    addi $r6, $r6, 1
    addi $r4, $r4, -1
    movi $r3, 1
    beqz $r4, dac_end
    /* housekeeping spread over k & 63 = 0..3, one SYSRAM access per sample, so no release waits on several */
    andi $r0, $r6, 60
    bnez $r0, cplay_load          /* the other 60 samples: two instructions */
    andi $r0, $r6, 3
    beqz $r0, 1f
    addi $r0, $r0, -1
    beqz $r0, 2f
    addi $r0, $r0, -1
    beqz $r0, 3f
    j cplay_slot3
1:
    swi $r6, [$fp + MB_DAC + 48]
    j cplay_load
2:
    lwi $r15, [$fp + MB_DAC + 44]
    j cplay_load
3:
    lwi $r0, [$fp + MB_DAC + 28]
    movi $r3, 2
    bnez $r0, dac_end
    j cplay_load
cplay_check:                      /* first sample only: all of it at once */
    swi $r6, [$fp + MB_DAC + 48]
    lwi $r15, [$fp + MB_DAC + 44]
    lwi $r0, [$fp + MB_DAC + 28]
    movi $r3, 2
    bnez $r0, dac_end
cplay_slot3:                      /* deadline and underrun: registers and data RAM only */
    mfsr $r0, $PFMC0
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    movi $r3, 3
    beqz $r0, dac_end
    sub $r0, $r15, $r6            /* ready (written as read 2 samples ago: conservative) */
    slti $r1, $r0, 64
    beqz $r1, cplay_load
    slt $r1, $r0, $r4
    movi $r3, 4
    bnez $r1, dac_end
cplay_load:
    andi $r0, $r6, 0xfff
    slli $r0, $r0, 2
    add $r0, $r7, $r0
    lwi $r2, [$r0]
    j cplay_wait
    /* PLAY with linear interpolation (MB_DAC+68 = 1 + s, N = 2^s outputs per ring word, s 1..3, cycle-paced).
     * I and Q live packed in r10 as two 16-bit lanes holding (value + 4096) << 3 (2048..6143 << 3 fits 16 bits
     * unsigned, so lanes never borrow), stepped by one add of r7 = (next - this) << (3 - s) per output; since
     * 4096 = 0 mod 4096 the DC word is just (r10 >> 3) & 0x0fff0fff (r15).
     * Bus rules measured with BENCH: a DC store keeps the bus 21 cycles; loads from data RAM and ALU work run
     * meanwhile, but any other store or a SYSRAM load waits for it. So between two DC stores the loop only loads
     * and computes; everything a segment boundary needs (the ring word, the new step, two data RAM stores) is
     * done before the boundary output's deadline, from 48 cycles ahead. The resync path (16 us late) may store.
     * lp: outputs left in the segment, r3: ring pointer. DVARS +48 N, +52 3 - s, +56 s, +64 written
     * count, +72 trace pointer (0x02044000.., 0 = off). */
pli:
    addi $r0, $r0, -1             /* s */
    swi $r0, [$r8 + 56]
    movi $r1, 3
    sub $r1, $r1, $r0
    swi $r1, [$r8 + 52]
    movi $r1, 1
    sll $r1, $r1, $r0
    swi $r1, [$r8 + 48]
    sll $r4, $r4, $r0             /* outputs */
    swi $r4, [$fp + MB_DAC + 20]  /* so dac_end reports outputs played */
    swi $r15, [$r8 + 64]
    lwi $r1, [$fp + MB_DAC + 72]
    swi $r1, [$r8 + 72]
    load32 $r3, RING_SYS          /* r3: ring pointer from here on */
    load32 $r15, 0x0fff0fff
    lwi $r2, [$r8 + 4]            /* the null word, biased: the first segment ramps from it */
    andi $r2, $r2, 0xfff
    lwi $r1, [$r8 + 8]
    andi $r1, $r1, 0xfff
    slli $r1, $r1, 16
    or $r2, $r2, $r1
    load32 $r0, 0x08000800
    xor $r2, $r2, $r0
    add $r2, $r2, $r0
    slli $r10, $r2, 3
    movi $r1, 0
    mfsr $r5, $PFMC0              /* first deadline: 256 cycles out, past the start-up accesses */
    addi $r5, $r5, 256
    slli $r5, $r5, 8
    swi $r6, [$fp + MB_DAC + 48]  /* first word: publish it here, pli_end checks the rest */
    j pli_end
pli_make:
    lwi $r0, [$r8 + 72]
    beqz $r0, 1f
    swi $r1, [$r0]                /* trace: lateness of the output just stored */
    addi $r0, $r0, 4
    slli $r1, $r0, 16
    srli $r1, $r1, 31
    beqz $r1, 2f
    movi $r0, 0
2:
    swi $r0, [$r8 + 72]
1:
    srli $r2, $r10, 3
    and $r2, $r2, $r15
    lwi $r0, [$r8 + 12]
pli_poll:
    mfsr $r1, $PFMC0
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, pli_poll
    swi $r2, [$r9]
    add $r5, $r5, $r0
    srli $r0, $r1, 19
    bnez $r0, pli_resync
pli_next:
    addi $r4, $r4, -1
    beqz $r4, pli_count
    add $r10, $r10, $r7
    addi $lp, $lp, -1
    bnez $lp, pli_make
    j pli_end
pli_resync:                       /* 16+ us late: catch the deadline up, count it */
    add $r5, $r5, $r1
    lwi $r0, [$r8 + 24]
    addi $r0, $r0, 1
    swi $r0, [$r8 + 24]
    j pli_next
pli_count:
    movi $r3, 1
    j dac_end
pli_end:                          /* r10 is the next segment's start; fetch word r6 (at r3) for its step */
    andi $r0, $r6, 60
    bnez $r0, 5f
    andi $r0, $r6, 3
    beqz $r0, 1f
    addi $r0, $r0, -1
    beqz $r0, 2f
    addi $r0, $r0, -1
    beqz $r0, 3f
    mfsr $r0, $PFMC0              /* slot 3: deadline and underrun (r3 is the ring pointer: only r0/r1 here) */
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    beqz $r0, 7f
    lwi $r0, [$r8 + 64]
    sub $r0, $r0, $r6             /* words ready */
    slti $r1, $r0, 64
    beqz $r1, 5f
    lwi $r1, [$r8 + 56]
    srl $r1, $r4, $r1             /* words left */
    slt $r1, $r0, $r1
    beqz $r1, 5f
    movi $r3, 4
    j dac_end
7:
    movi $r3, 3
    j dac_end
1:
    swi $r6, [$fp + MB_DAC + 48]
    j 5f
2:
    lwi $r0, [$fp + MB_DAC + 44]
    swi $r0, [$r8 + 64]
    j 5f
3:
    lwi $r0, [$fp + MB_DAC + 28]
    beqz $r0, 5f
    movi $r3, 2
    j dac_end
5:                                /* no stores from here on: the previous word is r10 >> 3 (exact at a start) */
    movi $r0, -20480              /* 80 cycles before the deadline, or now */
    add $r7, $r5, $r0
4:
    mfsr $r0, $PFMC0
    slli $r0, $r0, 8
    sub $r0, $r0, $r7
    bltz $r0, 4b
    lwi $r0, [$r3]
    and $r0, $r0, $r15
    load32 $r7, 0x08000800
    xor $r0, $r0, $r7
    add $r0, $r0, $r7
    srli $r7, $r10, 3
    sub $r7, $r0, $r7
    lwi $r0, [$r8 + 52]
    sll $r7, $r7, $r0
    addi $r6, $r6, 1
    addi $r3, $r3, 4
    andi $r0, $r6, 0xfff
    bnez $r0, 6f
    load32 $r3, RING_SYS
6:
    lwi $lp, [$r8 + 48]
    j pli_make
    /* Command 8: DPLAY. Samples are ready DC words in a data RAM ring, so reading them is free while the last DC
     * store is on the bus; the host fills the ring through the download agent;
     * a word's bit 14 is its lap's parity, so the program sees in data RAM whether the next words are there. Blocks of
     * 4096, a sixth of the ring. The block's work (pointer wrap, time limit, SYSRAM store of the played count, check) is
     * spread over its first 8 samples and loads nothing from SYSRAM: such a load waits behind the DC stores and put one
     * or two samples a block ~0.1-0.3 us late, where the wrong QPSK symbols sat. The 8 are played before the check, so
     * it asks for 16 words more than a block. A stop: the host stops feeding, or for a repeated ring tags it.
     * +44: the tag bit, or 0 to repeat one ring. (Not +72: dac_end copies from the address there, so it must be 0;
     * the tag there hung the program, 2026-12-18.)
     * +0: blocks between two re-arms of the TX path (TX_ARM): now and then the PHY switches it off by itself.
     * Host: +8/+12 null, +16 period (1/256 cycle), +20 count, +24 max us. r2 sample, r3 ring pointer, r4 left in
     * the block, r5 deadline, r6 left in all, r7 worst lateness, r10 period, r15 samples on time (< 16 cycles),
     * lp sum of the words played (+76, the host checks it). DVARS as PLAY, +68 count. */
dplay:
    movi $r0, 0xf8
    swi $r0, [$fp + MB_PHASE]
    load32 $r8, DVARS
    load32 $r9, TONE_DC
    load32 $r10, TIMER
    movi $r2, 0
    swi $r2, [$r8 + 24]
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
    mfsr $r0, $MSC_CFG
    andi $r0, $r0, 4
    movi $r3, 5
    beqz $r0, dac_end
    movi $r3, 1
    beqz $r4, dac_end
    move $r6, $r4
    swi $r4, [$r8 + 68]
    movi $r0, 1
    mtsr $r0, $PFM_CTL
    isb
    lwi $r0, [$fp + MB_DAC + 24]
    load32 $r1, DAC_MAXUS
    slt $r2, $r1, $r0
    beqz $r2, 1f
    move $r0, $r1
1:
    slli $r0, $r0, 7
    swi $r0, [$r8 + 20]
    lwi $r10, [$fp + MB_DAC + 16]
    load32 $r3, RING_D
    movi $r0, 0
    swi $r0, [$r8 + 72]           /* the tag of this lap's words */
    lwi $r0, [$fp + MB_DAC + 44]
    swi $r0, [$r8 + 76]
    lwi $r0, [$fp + MB_DAC + 0]   /* re-arm TX every so many blocks; 0: never */
    swi $r0, [$r8 + 80]
    swi $r0, [$r8 + 84]
    movi $r7, 0
    movi $r15, 0
    movi $lp, 0
    mfsr $r5, $PFMC0
    swi $r5, [$r8 + 16]
    addi $r5, $r5, 256
    slli $r5, $r5, 8
dp_block:
    load32 $r0, RING_D_END
    bne $r3, $r0, 1f
    load32 $r3, RING_D
    lwi $r0, [$r8 + 72]           /* a new lap: the other tag */
    lwi $r1, [$r8 + 76]
    xor $r0, $r0, $r1
    swi $r0, [$r8 + 72]
1:
    slti $r0, $r6, 16
    bnez $r0, dp_tail
    dp_sample
    mfsr $r0, $PFMC0
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    beqz $r0, dp_deadline
    dp_sample
    dp_sample
    lwi $r1, [$r8 + 68]
    sub $r1, $r1, $r6
    swi $r1, [$fp + MB_DAC + 48]
    dp_sample
    dp_sample
    movi $r1, (4096 + 16 - 5)     /* the last word that must be there: 5 of this block are out */
    slt $r0, $r6, $r1
    beqz $r0, 1f
    move $r1, $r6
1:
    slli $r1, $r1, 2
    add $r4, $r3, $r1
    addi $r4, $r4, -4
    dp_sample
    lwi $r1, [$r8 + 72]
    load32 $r0, RING_D_END
    slt $r0, $r4, $r0
    bnez $r0, 1f
    load32 $r0, (RING_D_END - RING_D)
    sub $r4, $r4, $r0
    lwi $r0, [$r8 + 76]
    xor $r1, $r1, $r0
1:
    lwi $r4, [$r4]
    xor $r4, $r4, $r1
    dp_sample
    andi $r4, $r4, DP_TAG
    bnez $r4, dp_underrun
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
    movi $r4, (4096 - 8)
    slt $r0, $r6, $r4
    beqz $r0, 1f
    move $r4, $r6
1:
    sub $r6, $r6, $r4
    j dp_loop
dp_tail:                          /* the last < 16 samples: everything at once */
    mfsr $r0, $PFMC0
    lwi $r1, [$r8 + 16]
    sub $r0, $r0, $r1
    lwi $r1, [$r8 + 20]
    slt $r0, $r0, $r1
    beqz $r0, dp_deadline
    lwi $r1, [$r8 + 68]           /* played = count - left */
    sub $r1, $r1, $r6
    swi $r1, [$fp + MB_DAC + 48]
    slli $r0, $r6, 2
    add $r0, $r3, $r0
    addi $r0, $r0, -4
    lwi $r0, [$r0]
    lwi $r1, [$r8 + 72]
    xor $r0, $r0, $r1
    andi $r0, $r0, DP_TAG
    bnez $r0, dp_underrun
    move $r4, $r6
    movi $r6, 0
dp_loop:
    lwi.bi $r2, [$r3], 4
    bitci $r2, $r2, DP_TAG
    add $lp, $lp, $r2
3:
    mfsr $r1, $PFMC0
    slli $r1, $r1, 8
    sub $r1, $r1, $r5
    bltz $r1, 3b
    swi $r2, [$r9]
    add $r5, $r5, $r10
    slti $r0, $r1, 4096
    add $r15, $r15, $r0
    slt $r0, $r7, $r1
    beqz $r0, 1f
    move $r7, $r1
1:
    addi $r4, $r4, -1
    bnez $r4, dp_loop
    bnez $r6, dp_block
    movi $r3, 1
    j dp_exit
dp_deadline:
    movi $r3, 3
    j dp_exit
dp_underrun:
    movi $r3, 4
dp_exit:
    move $r4, $r6                 /* left, for dac_end */
    swi $r7, [$r8 + 32]
    lwi $r0, [$fp + MB_DAC + 20]
    sub $r0, $r0, $r6
    sub $r0, $r0, $r15
    swi $r0, [$r8 + 28]
    swi $lp, [$fp + MB_DAC + 76]
    j dac_end
    /* Command 7: let the host see memory it can't map (data RAM): copy it into the PLAY ring */
copy:
    lwi $r0, [$fp + MB_DAC + 0]
    lwi $r2, [$fp + MB_DAC + 4]
    load32 $r1, RING_SYS
    beqz $r2, 2f
1:
    lwi $r3, [$r0]
    swi $r3, [$r1]
    addi $r0, $r0, 4
    addi $r1, $r1, 4
    addi $r2, $r2, -1
    bnez $r2, 1b
2:
    j command_done
    /* Command 6: how long one bus access takes, measured on $PFMC0 */
bench:
    movi $r6, 0
    mfsr $r0, $MSC_CFG
    andi $r0, $r0, 4
    beqz $r0, 9f
    movi $r0, 1
    mtsr $r0, $PFM_CTL
    isb
    lwi $r9, [$fp + MB_DAC + 0]
    lwi $r1, [$fp + MB_DAC + 4]
    lwi $r4, [$fp + MB_DAC + 8]
    lwi $r2, [$fp + MB_DAC + 12]
    dsb
    mfsr $r5, $PFMC0
    movi $r3, 1
    beq $r1, $r3, 2f
    movi $r3, 2
    beq $r1, $r3, 3f
    load32 $r8, DVARS
    load32 $r7, RING_SYS
    movi $r3, 3
    beq $r1, $r3, 4f
    movi $r3, 4
    beq $r1, $r3, 5f
    movi $r3, 5
    beq $r1, $r3, 6f
    movi $r3, 6
    beq $r1, $r3, 7f
    movi $r3, 7
    beq $r1, $r3, 10f
    movi $r3, 8
    beq $r1, $r3, 11f
    movi $r3, 9
    beq $r1, $r3, 12f
    movi $r3, 10
    beq $r1, $r3, 13f
1:
    .rept 16
    swi $r2, [$r9]
    .endr
    addi $r4, $r4, -1
    bnez $r4, 1b
    dsb
    j 8f
2:
    .rept 16
    lwi $r0, [$r9]
    .endr
    addi $r4, $r4, -1
    bnez $r4, 2b
    j 8f
3:
    .rept 16
    swi $r2, [$r9]
    dsb
    .endr
    addi $r4, $r4, -1
    bnez $r4, 3b
    j 8f
4:                                /* store + 8 ALU ops: do they overlap the store? */
    .rept 16
    swi $r2, [$r9]
    addi $r0, $r0, 1
    addi $r1, $r1, 1
    addi $r3, $r3, 1
    addi $r6, $r6, 1
    addi $r0, $r0, 1
    addi $r1, $r1, 1
    addi $r3, $r3, 1
    addi $r6, $r6, 1
    .endr
    addi $r4, $r4, -1
    bnez $r4, 4b
    dsb
    j 8f
5:                                /* load-multiple, 4 words per instruction, from the address */
    .rept 4
    lmw.bi $r0, [$r9], $r3, 0
    .endr
    addi $r4, $r4, -1
    bnez $r4, 5b
    j 8f
6:                                /* store + data RAM load */
    .rept 16
    swi $r2, [$r9]
    lwi $r0, [$r8]
    .endr
    addi $r4, $r4, -1
    bnez $r4, 6b
    dsb
    j 8f
10:                               /* store + mfsr $PFMC0 */
    .rept 16
    swi $r2, [$r9]
    mfsr $r0, $PFMC0
    .endr
    addi $r4, $r4, -1
    bnez $r4, 10b
    j 8f
11:                               /* store + 5 data RAM loads */
    .rept 16
    swi $r2, [$r9]
    lwi $r0, [$r8]
    lwi $r1, [$r8 + 4]
    lwi $r3, [$r8 + 8]
    lwi $r6, [$r8 + 12]
    lwi $r0, [$r8 + 16]
    .endr
    addi $r4, $r4, -1
    bnez $r4, 11b
    j 8f
12:                               /* store + 20 ALU */
    .rept 16
    swi $r2, [$r9]
    .rept 20
    addi $r0, $r0, 1
    .endr
    .endr
    addi $r4, $r4, -1
    bnez $r4, 12b
    j 8f
13:                               /* store + 2 taken jumps */
    .rept 16
    swi $r2, [$r9]
    j 14f
14:
    j 15f
15:
    .endr
    addi $r4, $r4, -1
    bnez $r4, 13b
    j 8f
7:                                /* store + SYSRAM load (today's PLAY pair) */
    .rept 16
    swi $r2, [$r9]
    lwi $r0, [$r7]
    .endr
    addi $r4, $r4, -1
    bnez $r4, 7b
    dsb
8:
    mfsr $r6, $PFMC0
    sub $r6, $r6, $r5
9:
    swi $r6, [$fp + MB_RESULT + 0]
    j command_done
    /* Command 5: what kind of core this is, and whether it has a cycle counter. Each step is announced in
     * MB_PHASE first (0xe1..0xe5), so a trap names the instruction. PFM registers are touched only if
     * MSC_CFG says the option exists and the host asked for stage 1. */
probe:
    movi $r0, 0
    swi $r0, [$fp + MB_RESULT + 12]
    swi $r0, [$fp + MB_RESULT + 16]
    movi $r0, 0xe1
    swi $r0, [$fp + MB_PHASE]
    dsb
    mfsr $r0, $CPU_VER
    swi $r0, [$fp + MB_RESULT + 0]
    movi $r0, 0xe2
    swi $r0, [$fp + MB_PHASE]
    dsb
    mfsr $r0, $PSW
    swi $r0, [$fp + MB_RESULT + 4]
    movi $r0, 0xe3
    swi $r0, [$fp + MB_PHASE]
    dsb
    mfsr $r4, $MSC_CFG
    swi $r4, [$fp + MB_RESULT + 8]
    lwi $r0, [$fp + MB_DAC + 0]
    beqz $r0, probe_done
    andi $r0, $r4, 4
    beqz $r0, probe_done
    movi $r0, 0xe4
    swi $r0, [$fp + MB_PHASE]
    dsb
    movi $r0, 0
    mtsr $r0, $PFMC0
    movi $r0, 1                   /* EN0, SEL0 0 = cycles, KS0/KU0 0 = count in both modes */
    mtsr $r0, $PFM_CTL
    isb
    movi $r0, 0xe5
    swi $r0, [$fp + MB_PHASE]
    dsb
    load32 $r10, TIMER
    lwi $r2, [$r10]
1:
    lwi $r3, [$r10]
    beq $r3, $r2, 1b
    mfsr $r4, $PFMC0
    sethi $r1, 0x18               /* 100000 us = 0x186a0 */
    ori $r1, $r1, 0x6a0
    add $r3, $r3, $r1
2:
    lwi $r2, [$r10]
    sub $r2, $r2, $r3
    bltz $r2, 2b
    mfsr $r5, $PFMC0
    sub $r5, $r5, $r4
    swi $r5, [$fp + MB_RESULT + 12]
    mfsr $r0, $PFM_CTL
    swi $r0, [$fp + MB_RESULT + 16]
probe_done:
    movi $r0, 0xe0
    swi $r0, [$fp + MB_PHASE]
    j command_done
dac_end:
    /* TX off by the program itself, whatever the host does next */
    load32 $r10, TIMER                /* PLAY's interpolator uses r10 */
    lwi $r0, [$fp + MB_DAC + 72]      /* PLAY trace: copy it into the ring for the host */
    beqz $r0, 2f
    load32 $r1, RING_SYS
    movi $r2, 4096
1:
    lwi $r6, [$r0]
    swi $r6, [$r1]
    addi $r0, $r0, 4
    addi $r1, $r1, 4
    addi $r2, $r2, -1
    bnez $r2, 1b
    load32 $r9, TONE_DC
2:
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
    load32 $r1, RST_CTRL
    load32 $r2, RST_TXOFF
    swi $r2, [$r1]
    dsb
    swi $r0, [$r1]
    dsb
    lwi $r0, [$r10]
    lwi $r1, [$r8 + 36]
    sub $r0, $r0, $r1
    swi $r0, [$fp + MB_DAC + 36]
    lwi $r0, [$fp + MB_DAC + 20]
    sub $r0, $r0, $r4
    swi $r0, [$fp + MB_DAC + 32]
    swi $r3, [$fp + MB_DAC + 40]
    lwi $r0, [$r8 + 24]
    swi $r0, [$fp + MB_DAC + 52]
    lwi $r0, [$r8 + 28]
    swi $r0, [$fp + MB_DAC + 60]
    lwi $r0, [$r8 + 32]
    swi $r0, [$fp + MB_DAC + 64]
    j command_done
    .size _start, .-_start

    .align 2
dac_cos:                          /* round(32767 * cos(2 pi k / 256)) */
    .hword 32767, 32757, 32728, 32678, 32609, 32521, 32412, 32285, 32137, 31971, 31785, 31580, 31356, 31113, 30852, 30571
    .hword 30273, 29956, 29621, 29268, 28898, 28510, 28105, 27683, 27245, 26790, 26319, 25832, 25329, 24811, 24279, 23731
    .hword 23170, 22594, 22005, 21403, 20787, 20159, 19519, 18868, 18204, 17530, 16846, 16151, 15446, 14732, 14010, 13279
    .hword 12539, 11793, 11039, 10278, 9512, 8739, 7962, 7179, 6393, 5602, 4808, 4011, 3212, 2410, 1608, 804
    .hword 0, -804, -1608, -2410, -3212, -4011, -4808, -5602, -6393, -7179, -7962, -8739, -9512, -10278, -11039, -11793
    .hword -12539, -13279, -14010, -14732, -15446, -16151, -16846, -17530, -18204, -18868, -19519, -20159, -20787, -21403, -22005, -22594
    .hword -23170, -23731, -24279, -24811, -25329, -25832, -26319, -26790, -27245, -27683, -28105, -28510, -28898, -29268, -29621, -29956
    .hword -30273, -30571, -30852, -31113, -31356, -31580, -31785, -31971, -32137, -32285, -32412, -32521, -32609, -32678, -32728, -32757
    .hword -32767, -32757, -32728, -32678, -32609, -32521, -32412, -32285, -32137, -31971, -31785, -31580, -31356, -31113, -30852, -30571
    .hword -30273, -29956, -29621, -29268, -28898, -28510, -28105, -27683, -27245, -26790, -26319, -25832, -25329, -24811, -24279, -23731
    .hword -23170, -22594, -22005, -21403, -20787, -20159, -19519, -18868, -18204, -17530, -16846, -16151, -15446, -14732, -14010, -13279
    .hword -12539, -11793, -11039, -10278, -9512, -8739, -7962, -7179, -6393, -5602, -4808, -4011, -3212, -2410, -1608, -804
    .hword 0, 804, 1608, 2410, 3212, 4011, 4808, 5602, 6393, 7179, 7962, 8739, 9512, 10278, 11039, 11793
    .hword 12539, 13279, 14010, 14732, 15446, 16151, 16846, 17530, 18204, 18868, 19519, 20159, 20787, 21403, 22005, 22594
    .hword 23170, 23731, 24279, 24811, 25329, 25832, 26319, 26790, 27245, 27683, 28105, 28510, 28898, 29268, 29621, 29956
    .hword 30273, 30571, 30852, 31113, 31356, 31580, 31785, 31971, 32137, 32285, 32412, 32521, 32609, 32678, 32728, 32757

