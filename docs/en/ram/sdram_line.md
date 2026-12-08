# Line requests of the SDRAM controller

## 1. What a line request is

A request with `line = 1` moves the four words that start at the word address given (its two low bits are ignored), the 16 bytes of one cache line, in one opening of the row.

| Part | Word access | Line access |
| :--- | :--- | :--- |
| Commands (closed page) | ACTIVE, one READ or WRITE with auto-precharge | ACTIVE, four READ or WRITE two clocks apart, auto-precharge on the last |
| Commands (open page) | READ or WRITE directly if the row is open, otherwise PRECHARGE and ACTIVE first | the four READ or WRITE two clocks apart, without auto-precharge, with the PRECHARGE and the ACTIVE first if the row is not open |
| Beats on the data pins | 2 | 8, with no gap |
| Handshakes between clock domains | 1 | 1 |
| Data | `wdata`, `be`, `rdata` | word 0 as before; words 1 to 3 on `wdata_x`, `be_x`, `rdata_x`, 32 bits each, word 1 in the lowest bits |

The four words of a line are in the same row and bank because a line is aligned to 16 bytes and the column is the low bits of the word address.

### 1.1. Wide line of eight words

With the generic `line_words` equal to 8, the controller also serves a wide line request (`line = 1` and `line_wide = 1`), which moves the eight words aligned to 32 bytes in one opening: ACTIVE, eight READ or WRITE two clocks apart (with `dq_width` equal to 16, 16 beats on the pins, one command per word) and auto-precharge on the last in closed page. Words 4 to 7 travel on `wdata_y`, `be_y` and `rdata_y` (128 bits and 16 byte-enable bits), with word 4 in the lowest bits. The chip column loses one more low bit (three word bits in the line instead of two), and the eight words are in the same row and bank because 32 aligned bytes are at most 16 columns of a 1024-column chip. The last command comes $7 \cdot \text{BEATS}$ clocks after the first (14 with `dq_width` equal to 16), well after tRAS, so the auto-precharge breaks no chip timing; the interval to the next ACTIVE is the longer of tRC, $t_{RCD} + 7 B + CL + B + 2$ and $t_{RCD} + 8 B + t_{WR} + t_{RP}$, with $B$ the beats per word. The four-word line request stays valid beside it (the instruction fetch uses it), and with `line_words` equal to 4 the `line_wide` signal is ignored and no register for words 4 to 7 is generated.

## 2. Timing

| Item | Rule |
| :--- | :--- |
| Spacing of the commands | 2 clocks, the length of a burst of two |
| Read data | Beat m (0 to 7, and up to 15 in a wide line) is sampled CAS latency + 2 + m clocks after the first READ |
| Next ACTIVE after a line | The longer of tRC, the last READ plus CAS latency and the burst, and the last WRITE plus the burst, tWR and tRP |
| Chip model | Accepts a second READ two clocks after the first in an open row; it fails the simulation on any broken timing |

## 3. Where it is used

The arbiter carries a line request from master A (the core's bridge) with the extra words and answers with the extra words; master B (the debug port) moves one word at a time. The bridge of the core (`sdram_cpu_bridge`) takes `line` with `rden` or `wren` and keeps the contract that `rdata` and `rdata_x` change only on `mem_advance`.

A line read takes 7 clocks of the core against 20 for four word reads in the system test (core clock 8 times slower than the SDRAM clock).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
