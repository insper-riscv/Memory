# sdram_dbg_master

## 1. Role of the component in the SoC

The SDRAM debug master runs, on the controller clock, the read, write and fill commands that a host sends through the JTAG port. It is master B of the SDRAM arbiter, next to the data bridge and the instruction bridge of the core, and it accesses the same chip the core uses. The host can thus read and write any word while the core runs, is stopped or hangs. The host view (JTAG registers, commands and limits) is in [sdram_debug.md](sdram_debug.md), and this document describes the controller side.

## 2. Interface

### 2.1. Generics

| Generic | Type | Default | Meaning |
| :--- | :--- | ---: | :--- |
| `addr_bits` | natural from 23 to 25 | 24 | bits of the word address (23 is the 32 MB SDRAM of the DE0-Nano); with 25 (the 128 MB SDRAM of the DE2-115), bit 3 of `i_op` is bit 24 of the address |
| `timeout_cycles` | natural | $2^{16}$ | cycles of waiting for the arbiter answer before the command is dropped |

### 2.2. Ports

| Port | Direction | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `i_clk` | input | 1 | module clock, the controller's |
| `i_rst` | input | 1 | synchronous reset, active at `'1'` |
| `i_cmd_tog` | input | 1 | command toggle from the host (any clock), each flip is a new command |
| `o_done_tog` | output | 1 | toggle that acknowledges the finished command |
| `i_op` | input | 4 | debug command code, 0 to 7 in bits 2 to 0, and bit 24 of the address in bit 3 when `addr_bits` is 25 |
| `i_be` | input | 4 | byte enables of the writes |
| `i_addr` | input | 24 | word address of the command |
| `i_data` | input | 32 | write data or, in command 4, the number of words of the fill |
| `o_rsp_addr` | output | 24 | last word accessed |
| `o_rsp_data` | output | 32 | data returned by port B on the last access |
| `o_rsp_status` | output | 8 | bit 1 flags an error (controller did not answer), bit 2 flags SDRAM initialized, bit 4 flags hold active, the others are 0 |
| `i_init_done` | input | 1 | the SDRAM initialization has finished, from any clock |
| `o_b_req_tog` | output | 1 | request toggle to the arbiter |
| `i_b_ack_tog` | input | 1 | acknowledge toggle, equal to `o_b_req_tog` when the request has been served |
| `o_b_we` | output | 1 | write (`'1'`) or read (`'0'`) |
| `o_b_addr` | output | `addr_bits` | word address |
| `o_b_wdata` | output | 32 | write data |
| `o_b_be` | output | 4 | byte enables of the write |
| `i_b_rdata` | input | 32 | read data |
| `o_core_hold` | output | 1 | request to stop the core, `'1'` keeps the core in reset; set and cleared by command 7 and back to `'0'` on the reset of the module |

## 3. Behavior

### 3.1. Command protocol

A command is a flip of `i_cmd_tog`, with `i_op`, `i_be`, `i_addr` and `i_data` stable from the flip until the answer, which is a flip of `o_done_tog`. `i_cmd_tog` and `i_init_done` cross a two-stage synchronizer to the module clock, and a command is pending while the synchronized `i_cmd_tog` differs from `o_done_tog`. When the command finishes, `o_done_tog` takes the value of the synchronized `i_cmd_tog`, which makes the two equal. The result (`o_rsp_*`) stays stable from before that flip until the next command is accepted.

### 3.2. Commands

| `i_op` | Effect |
| ---: | :--- |
| 0 | nothing, answers without accessing the memory |
| 1 | reads the word at `i_addr` |
| 2 | writes `i_data` to the word at `i_addr`, bytes by `i_be` |
| 3 | writes `i_data` (all bytes) to `count` consecutive words from `i_addr`; with `count` equal to 0, answers without writing |
| 4 | sets `count` to the low 25 bits of `i_data`, up to $2^{24}$ words, the whole SDRAM |
| 5 | reads the word after the one accessed last |
| 6 | writes `i_data` to the word after the one accessed last, bytes by `i_be` |
| 7 | control, chosen by bits 2 to 0 of `i_be` (table below) |

Bit 3 of `i_op` has an effect only with `addr_bits` equal to 25, and otherwise the codes 8 to 15 repeat those of 0 to 7.

| `i_be` (bits 2 to 0) | Control | Effect |
| ---: | :--- | :--- |
| 0 | hold | `o_core_hold` takes `i_data(0)`, and the command answers at once |
| 1 | crc32 | reads $n$ words from `i_addr`, with $n$ equal to the 25 low bits of `i_data`, and returns their CRC-32 in `o_rsp_data` |
| 2 to 7 | none | only answer (the seek of 2 belongs to the JTAG core and does not arrive here) |

The CRC-32 uses the reflected polynomial $\texttt{0xEDB88320}$, initial value and final inversion all 1, and each word enters with its bytes from the lowest to the highest address, which gives the `zlib.crc32` of the bytes read. With $n$ equal to 0 the result is 0 and nothing is read. `o_rsp_addr` ends at the last word read.

With `addr_bits` equal to 23, bit 23 of `i_addr` is ignored, and `o_rsp_addr` returns the low 24 bits of the last word accessed (bit 24 does not appear with 25).

The value of `count` is 1 after reset and is kept between commands. The register has 25 bits because a fill of the whole SDRAM is $2^{24}$, which does not fit in 24 bits (see [FILL_COUNT_24_BITS.md](../bugs/FILL_COUNT_24_BITS.md)).

### 3.3. State machine

| State | Action | Next state |
| :--- | :--- | :--- |
| `ST_IDLE` | with a pending command, latches `i_op`, `i_be` and `i_data`, clears the error and runs the command; reads and writes issue a request to the arbiter (address, `o_b_we`, data and mask, flip of `o_b_req_tog`, clear of the wait counter), commands 0 and 4 and command 3 with a zero `count` answer at once | `ST_WAIT`, or stays |
| `ST_WAIT` | waits for `i_b_ack_tog` to equal `o_b_req_tog`; on receiving it, stores the accessed word in `o_rsp_addr` and `i_b_rdata` in `o_rsp_data` | `ST_NEXT` |
| `ST_FIN` | in command 7 with the CRC, `o_rsp_data` already has the result, and this state flips `o_done_tog` one cycle later, so the result is stable before the answer | `ST_IDLE` |
| `ST_NEXT` | in command 3 with words remaining, issues the write of the next word; otherwise answers | `ST_WAIT` or `ST_IDLE` |

The fill writes $\text{count}$ words, with $\text{count} - 1$ of them remaining after the first, and `o_rsp_addr` ends at the last word written. The data in `o_rsp_data` is copied from `i_b_rdata` at the end of every access, writes included, so it only has meaning after a read.

If `i_b_ack_tog` does not reach `o_b_req_tog` within $\text{timeout\_cycles} + 1$ cycles of `ST_WAIT`, the error bit of `o_rsp_status` rises, the command is dropped (a fill in progress ends there) and `o_done_tog` answers. The request is not cancelled, and the request toggle returns to its initial value only on reset.

### 3.4. Latency

The command is seen 2 edges of `i_clk` after the flip of `i_cmd_tog` is sampled, through the two-stage synchronizer, and execution starts on the next edge. Each access costs 1 cycle to issue the request, the arbiter and controller time until the acknowledge, and 1 cycle in `ST_NEXT`. The rate of a fill is that of the arbiter with the controller, around 15 cycles per word according to [sdram_debug.md](sdram_debug.md).

## 4. Integration

| Item | Description |
| :--- | :--- |
| Instantiated in | `src/cyclone-v/external-data/external-data_top.vhd` of the Insper-RISC-V repository (instance `inst_sdram_debug`, on the controller clock) and `src/RAM/SoC/sim/sdram_system.vhd` (instance `inst_dbg`) |
| Receives commands from | `sdram_jtag_core`, directly in simulation and through the wrapper `src/RAM/FPGA/Cyclone-V/sdram_jtag_shell.vhd` (which holds the Virtual JTAG) on the board |
| Delivers requests to | the master B port of `sdram_arbiter`, which carries them to the controller |
| Uses | the `synchronizer` of the Common-Components library, two instances, one for `i_cmd_tog` and one for `i_init_done` |

The core memory map sees the SDRAM from `0x40000000`, and a word address $a$ of the command corresponds to the byte address $0\text{x}40000000 + 4a$ seen by the core. The arbiter alternates between the masters when more than one waits, and its behavior is in [sdram_debug.md](sdram_debug.md) and in the proof of [formal.md](../formal/formal.md).

## 5. Verification

The cocotb tests of `tests/python/unittests/ram/sdram_debug_port.py` run the complete system (controller, arbiter, debug master, JTAG core and chip model), declared as `SdramDebugPort` in `tests/python/tests.json`. The `SdramSystem` entry builds the same sources, but its tests exercise the core path and not the debug commands.

| Test | Checks |
| :--- | :--- |
| `test_write_and_read_back` | a write reads back and reaches the chip, including the highest word address and the byte masks |
| `test_the_core_and_the_host_see_the_same_memory` | what the core writes the host reads, and the reverse |
| `test_fill` | the fill writes exactly `count` words from the address and does not change the neighbors |
| `test_the_host_reaches_the_upper_half_of_a_128_mb_sdram` | with the 32-bit chip (entry `SdramDebugPort32`), bit 3 of `op` reaches the upper half of the $2^{25}$ words |
| `test_the_fill_count_reaches_the_whole_sdram` | the `count` register holds $2^{24}$ and $2^{24} - 1$ |
| `test_next_word_commands` | commands 5 and 6 follow the last word accessed |
| `test_traffic_from_the_core_and_the_host_together` | simultaneous accesses from the core and the host do not corrupt each other |
| `test_a_command_while_busy_is_dropped` | the command that arrives with the master busy is dropped and flagged |
| `test_other_instructions_are_a_bypass` | another JTAG instruction sends nothing to the memory |
| `test_the_core_is_not_starved_by_a_long_fill` | a long fill does not delay the core beyond the arbiter bound |

The tests of command 7 are in `tests/python/unittests/ram/sdram_dbg_master.py` (entries `SdramDbgMaster` and `SdramDbgMaster23`, with the arbiter modeled by a dictionary) and in `sdram_debug_port.py`.

There is no formal proof of this block. The proof in [formal.md](../formal/formal.md) covers the arbiter, with master B modeled by the assumptions about the environment.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
