# dcache

## 1. Role of the component in the SoC

The dcache is the core's data cache. It sits on the memory path of the SDRAM and instruction region addresses, between the pipeline's memory stage and a memory port that moves one word at a time or one line of four words. Peripherals never go through it. The pipeline stays stopped while an access is in progress, so the cache serves one access at a time.

| Property | Value |
| :--- | :--- |
| Organization | Direct-mapped, 16-byte lines (four words) |
| Size | Generic `size_bits` (4 KB by default) |
| Write policy | Write-back with write-allocate, or write-through with write-around (generic `write_through`) |
| Regions served | SDRAM and instructions, told apart by one tag bit |
| RAM read | Registered, as in FPGA block RAMs |

The overview of the path from the core to the SDRAM, the cost measurements and the design choices are in [dcache_axi.md](../bus/dcache_axi.md) and [dcache_axi_decisions.md](../bus/dcache_axi_decisions.md). The reason for the write-through policy on platforms with a debug port is in [CACHE_HOST_COHERENCE.md](../bugs/CACHE_HOST_COHERENCE.md).

## 2. Interface

### 2.1. Generics

| Generic | Type | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `size_bits` | positive | 32768 | Cache size in bits, a power of two of at least 256 (two lines). 32768 is 4 KB and 4096 is 4 kbit |
| `window_bits` | natural from 26 to 29 | 26 | Width of the address window of the cache: $2^{\texttt{window\_bits}}$ bytes (26 is 64 MiB, 27 is 128 MiB). The tag stores the bits below it. With `ADDR_BITS` below it, the window is the whole address |
| `base_data` | 6-bit vector | `010000` | Bits 31 to 26 of the data-region addresses on the memory side (0x40000000); only bits 31 down to `window_bits` are used |
| `base_instr` | 6-bit vector | `001000` | Bits 31 to 26 of the instruction addresses on the memory side (0x20000000); only bits 31 down to `window_bits` are used |
| `instr_base_kib` | natural | 524288 | Base of the instruction region in KiB; whatever falls in it is treated as an instruction (0x20000000) |
| `instr_end_kib` | natural | 1048576 | Exclusive end of the instruction region in KiB (0x40000000) |
| `write_through` | boolean | false | True makes every store also go to memory and a store miss not bring the line in |
| `write_buffer` | natural 0 to 16 | 0 | Words of the write queue between the core and the memory; requires `write_through`, and 0 has no queue |
| `scratch_kib` | natural 0 to 256 | 0 | Size in KiB of the internal memory inside the SDRAM window, a power of two; 0 has no internal memory |
| `scratch_base_kib` | natural | 0 | Base of the internal memory in KiB, a multiple of its size |
| `hit_latency` | natural 1 to 2 | 2 | Clocks of a hit. With 2, the cache reads the RAMs in the cycle of the access; with 1, it reads one cycle earlier with `i_addr_nx` and the hit is ready one clock sooner (section 3.11). With 2 the hardware is the usual one |

### 2.2. Core-side ports

| Port | Direction | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `i_clk` | input | 1 | Module clock |
| `i_rst` | input | 1 | Reset, active at 1; invalidates every line |
| `i_addr` | input | 32 | Access address |
| `i_wdata` | input | 32 | Write data |
| `i_byteena` | input | 4 | Write byte enables, one bit per byte |
| `i_rden` | input | 1 | Read request |
| `i_wren` | input | 1 | Write request |
| `i_addr_nx` | input | 32 | Address that `i_addr` will have at the next pipeline advance (the `o_ex_ea` of the core); used only with `hit_latency` equal to 1 and can stay at 0 with 2 |
| `i_mem_advance` | input | 1 | The pipeline advanced, the completed access may be released |
| `o_ready` | output | 1 | Access completed; stays at 1 until `i_mem_advance` |
| `o_rdata` | output | 32 | Read data; changes only on the edge in which the pipeline advances |
| `i_flush` | input | 1 | Requests that every dirty line be written back; one pulse is enough |
| `i_invalidate` | input | 1 | At 1 in the same cycle as `i_flush`, drops every line after the write-back (default 0) |
| `i_bypass` | input | 1 | The access does not go through the cache (default 0) |
| `i_inval_region` | input | 1 | Pulse that drops the clean lines of the region from `i_inval_first` to `i_inval_last` (default 0) |
| `i_inval_first` | input | 32 | First byte address of the region to drop (default 0) |
| `i_inval_last` | input | 32 | Last byte address of the region to drop, included (default 0) |
| `o_miss` | output | 1 | One-cycle pulse at the start of each line fill |
| `o_flush_done` | output | 1 | One-cycle pulse at the end of the flush |
| `o_busy` | output | 1 | A flush is pending or in progress |

### 2.3. Memory-side ports

| Port | Direction | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `o_d_addr` | output | 32 | Request address, with the region base in bits 31 down to `window_bits` |
| `o_d_wdata` | output | 32 | Write data (word 0 of a line write) |
| `o_d_byteena` | output | 4 | Write byte enables |
| `o_d_rden` | output | 1 | Read request |
| `o_d_wren` | output | 1 | Write request |
| `o_d_line` | output | 1 | The request is for a line of four words |
| `o_d_wdata_x` | output | 96 | Words 1 to 3 of the line write data |
| `o_d_advance` | output | 1 | Equal to `i_d_ready`; the cache consumes the answer in the same cycle |
| `i_d_ready` | input | 1 | Request completed |
| `i_d_rdata` | input | 32 | Read data (word 0 of a line read) |
| `i_d_rdata_x` | input | 96 | Words 1 to 3 of the line read (default zeros) |

## 3. Behavior

### 3.1. Address split

With $I = \log_2(\texttt{size\_bits}) - 7$ index bits, the cache has $2^I$ lines and the address splits as in the table.

| Field | Address bits | Width |
| :--- | :--- | ---: |
| Word in line | 3 to 2 | 2 |
| Index | $I+3$ to 4 | $I$ |
| Tag | `window_bits`$-1$ to $I+4$ | $W-4-I$ |
| Region | Computed from `instr_base_kib` and `instr_end_kib`; becomes the most significant tag bit | 1 |

$$
\text{TAG\_BITS} = W - 3 - I
$$

Here $W$ is `window_bits`. Bits 31 to $W$ are not stored. In a memory-side request, the cache rebuilds them with bits 5 down to $W-26$ of `base_instr` (instruction region) or `base_data`. With the default size and `window_bits` equal to 26, $I = 8$ (256 lines) and the tag has 15 bits; with 27, the window covers the 128 MiB of the DE2-115 SDRAM and the tag has 16 bits. The width is fixed at generation by the memory map of the platform (`MEM_L1D_WINDOW_BITS`).

The choice of base, in the fill and in the write-back, uses the most significant tag bit (the region bit), for any size.

### 3.2. Core-side contract

The access stays on `i_addr`, `i_wdata`, `i_byteena`, `i_rden` and `i_wren` while the memory stage is stopped. `o_ready` rises when the access finishes and stays at 1 until `i_mem_advance`. `o_rdata` takes the read data only on the edge in which `i_mem_advance` completes a read access.

### 3.3. State machine

| Group | States | Function |
| :--- | :--- | :--- |
| Access | `S_IDLE`, `S_LOOK`, `S_DONE` | Wait, RAM lookup and delivery of the result |
| Write-back | `S_WB_RD`, `S_WB_CAP`, `S_WB_REQ`, `S_WB_WAIT` | Reads the four words of the dirty line and writes them to memory in one line request |
| Fill | `S_FILL_REQ`, `S_FILL_WAIT`, `S_FILL_GET` | Requests the line and stores the four words in the RAMs |
| Flush | `S_FL_TAG`, `S_FL_CHK`, `S_FL_NEXT` | Sweeps the lines one by one |
| Write-through | `S_WT_REQ`, `S_WT_WAIT` | Forwards the single-word store to memory |
| Uncached | `S_BY_REQ`, `S_BY_WAIT`, `S_BY_GET` | Reads one word from memory without consulting the cache |

In `S_IDLE`, a pending flush takes priority over an access. In `S_LOOK`, the decision follows the order of the table.

| Order | Condition | Next state | Effect |
| ---: | :--- | :--- | :--- |
| 1 | `i_bypass` at 1 and `i_wren` at 0 | `S_BY_REQ` | One-word load straight from memory |
| 2 | `i_wren` at 1 and (`write_through` or address in the instruction memory or `i_bypass` at 1) | `S_WT_REQ` | Store forwarded to memory |
| 3 | Hit | `S_DONE` | A load keeps the word read; a store marks the line dirty |
| 4 | Miss, line valid and dirty | `S_WB_RD` | Write-back and then fill |
| 5 | Miss, line clean or invalid | `S_FILL_REQ` | Fill |

A hit is the line being valid with the stored tag equal to the address tag. The validity and the dirty mark are read into registers on the same edge as the tag, and a region invalidation applied on that edge blocks the hit, so the selection of the line among all the lines of the cache is not in the hit path. That selection is split by the register: the position inside each group of lines, from the low index bits, is chosen before it, and the group, from the high bits, after it. In a store that follows order 2 and hits, the RAMs also receive the word, except when the address is in the instruction memory or `i_bypass` is at 1. The word of a store that hits is written to the RAMs in the cycle after `S_LOOK`, from the address, the data and the byte enables registered in that cycle, so the hit, which depends on the stored tag, drives only registers and not the write enable of the RAMs. The write ends before the lookup of the next access, so the result and the latency of the access do not change. A store to the instruction memory never changes the cache, neither on a hit nor on a miss; it is only forwarded to memory, where the region router completes it with no effect.

After the fill, the machine returns to `S_IDLE` and repeats the lookup, so the access that caused the miss is served as a hit. For a store without `write_through`, this marks the line dirty (write-allocate).

### 3.4. Latencies

Counted in `i_clk` cycles, from the cycle in which the access appears with the machine in `S_IDLE` to the first cycle with `o_ready` at 1. Let $k$ be the number of cycles the memory takes to answer, counted in the wait cycles of the corresponding state ($k \ge 1$).

| Access | Cycles |
| :--- | :--- |
| Load or store hit (no write-through) | $2$ |
| Miss with clean or invalid line | $9 + k$ |
| Miss with dirty line | $18 + k_w + k_r$, with $k_w$ in the write-back and $k_r$ in the fill |
| Store with write-through | $3 + k$ |
| Uncached load | $4 + k$ |

With `hit_latency` equal to 1 and a valid early read (section 3.11), the write-through store and the uncached load leave `S_IDLE` without going through `S_LOOK` and take $2 + k$ and $3 + k$ cycles.

The extra cycle of the uncached load is `S_BY_GET`, which reads `i_d_rdata` one cycle after `i_d_ready`, because the data changes only on the edge in which the memory advances. The same rule holds in the fill, where `S_FILL_GET` walks words 0 to 3 in four cycles.

### 3.5. Write-back

Each word of the line is read from the RAM (`S_WB_RD` and `S_WB_CAP`, two cycles per word) and accumulated in a 128-bit register. The line request uses the address $\text{base} \,\Vert\, \text{tag} \,\Vert\, \text{index} \,\Vert\, 0000_2$, with word 0 on `o_d_wdata` and words 1 to 3 on `o_d_wdata_x`. On `i_d_ready`, the line becomes clean. If the write-back came from a flush, the sweep continues; otherwise the fill follows.

### 3.6. Flush and invalidate

| Step | Description |
| :--- | :--- |
| Request | One cycle with `i_flush` at 1 registers the request, and `o_busy` rises in the next cycle. The value of `i_invalidate` in the last `i_flush` cycle decides whether the sweep drops the lines |
| Start | In `S_IDLE`, before any waiting access. An access already in `S_LOOK` or beyond finishes first, and an access that arrives later waits for the end |
| Sweep | For each line, `S_FL_TAG`, `S_FL_CHK` and `S_FL_NEXT`; a valid dirty line goes through the write-back first |
| End | After the last line, `o_flush_done` pulses and `o_busy` falls in the same cycle; with invalidate, every line becomes invalid |

The sweep of a cache with no dirty lines takes $3 \cdot 2^I$ cycles, plus the start cycle. A new `i_flush` during the sweep schedules one more sweep. `i_invalidate` alone, without `i_flush`, has no effect.

### 3.7. Region invalidation

A pulse on `i_inval_region` drops the **clean** lines of the addresses from `i_inval_first` to `i_inval_last`, which is what the FLASH controller asks for at the end of an erase or program. The cache stores the tag, not the full address, so it drops by index: every clean line whose index holds some address of the region, including the one of another region with the same index. With $N$ lines in the region and $L$ lines in the cache, the region drops the lines of index $i$ such that

$$
(i - i_{first}) \bmod L < N \qquad \text{or} \qquad N \ge L
$$

where $i_{first}$ is the index of the address `i_inval_first`. A region with `i_inval_last` below `i_inval_first` has no effect.

1. A dirty line is never dropped. Only the SDRAM has dirty lines, and the cache never writes the instruction memory.
2. The request is registered and applied in the next cycle; no line of the region hits from the third cycle after the pulse.
3. A fill in progress whose line falls in the region does not validate the line. The access that asked for it returns to `S_IDLE`, looks up again, misses and brings the line again, now with the new data.

### 3.8. Miss pulse

`o_miss` is at 1 in `S_FILL_REQ`, one cycle per fill. Uncached loads and write-through stores produce no pulse.

### 3.9. Write queue

With `write_buffer` above zero, a store that reaches `S_WT_REQ` enters a queue of `write_buffer` words (memory address, data and byte enables) and the machine goes straight to `S_DONE`, without waiting for the memory. A write block of the cache itself empties the queue in order, one word at a time, with the same request and `i_d_ready` contract of the memory side. With the queue full, the store waits in `S_WT_REQ` for a slot.

| Situation | Behavior |
| :--- | :--- |
| Line fill and load without cache | The request leaves only with the queue empty and the write block idle, so no load passes ahead of a store and the memory sees the stores in program order |
| Flush | The flush ends, and `o_busy` falls, only with the queue empty |
| Store with the queue free | $3$ cycles instead of $3 + k$ ($1$ with `hit_latency` equal to 1 and a valid early read) |

### 3.10. Internal memory

With `scratch_kib` above zero, the addresses from `scratch_base_kib` to `scratch_base_kib + scratch_kib` KiB are served by block RAMs of the cache itself, one per byte lane, without the tag, the lines or the memory. The window is aligned to its own size, so the selection compares only the address bits above the word address. In `S_LOOK` an access to the window has priority over the other decisions and goes to `S_DONE`; a read delivers the word read from the RAMs and a write is registered and applied in the next cycle, like the write of a hit. The latency is that of a hit (2 cycles, or 1 with the early read of section 3.11).

The internal memory holds only what the program writes after the reset, because the host loads the SDRAM behind the cache and does not see the window. An access to it never makes a memory request and does not change the cache.

### 3.11. One-clock hit

With `hit_latency` equal to 1, the data and tag RAMs and the internal memory are read one cycle before the access, with `i_addr_nx`, the effective address of the access in EX (the output of the ALU adder, `o_ex_ea` of the core). The early read happens in `S_IDLE` without a request and in `S_DONE`, the two states in which the next access can arrive; with a request in `S_IDLE`, the RAMs read the address of the request, as in the two-clock path.

In the first cycle of an access, the early tag read, compared with that of `i_addr`, and the valid bit, read with the tag from a one-bit RAM (`valid_ram`), decide the hit, with no wide mux in the path. The next state is `S_DONE`, and `o_ready` rises in the next cycle from a register, with no combinational path from the RAM to the ready. A write-through store with a free queue enters it in that same first cycle.

The cache checks by itself that the early read is valid. It is used only when the index and the word of `i_addr` are those of the registered `i_addr_nx`, when the last cycle was an early read and when no RAM write fell on the same edge and the same word (a load right after a store to the same word reads the old data). Otherwise, and on a cache miss, the access takes the two-clock path (`S_IDLE`, `S_LOOK`, `S_DONE`), so a wrong `i_addr_nx`, an access that crosses the word, a miss, a flush or a region invalidation only lose the gain and never change the data returned. The `valid` vector remains the validity of the two-clock path. `valid_ram` is 1 only for a valid line that a fill or a two-clock hit marked; reset, a flush with `i_invalidate` and a region invalidation clear it with a sweep of one line per cycle (`fast_off`), and while it runs the early read is off and accesses take the two-clock path. So a region invalidation takes effect for the early read from the cycle after the pulse.

| Path | Cycles of the access in MEM |
| :--- | ---: |
| Hit with a valid early read | 2 |
| Hit without it (two-clock path) | 3 |

The SoC of the Platform repository wires the core's `o_ex_ea` to `i_addr_nx` and passes the SoC generic `mem_l1d_hit_latency` on to the `hit_latency` generic of `dcache`.

## 4. Integration

| Instance | File | Connection |
| :--- | :--- | :--- |
| `inst_dcache` | `src/soc/soc.vhd` of the Platform repository | `write_through` true, `i_addr_nx` wired to the core's `o_ex_ea`, `i_flush` requested by `fence.i`, `i_invalidate` tied to 1, `i_inval_region` wired to the SoC port `i_inval_valid` (rewritten instruction region) and `i_bypass` set by the uncached page |
| `inst_cache` | `ext_axi_interconnect` of the Platform repository | Memory side wired to the AXI4 master (`axi_master_bridge`) through a multiplexer shared with the core's direct access; `i_flush` takes the request of peripheral 7 and `i_invalidate` takes bit 1 of the data written to it; `i_bypass` stays at its default |
| `inst_cache` | `src/cache/SoC/sim/sdram_dcache_system.vhd` | Memory side wired to `axi_master_bridge`, `axi_slave_word_bridge` and the SDRAM controller, for simulation |

In the interconnect, the region generics keep their defaults and only `base_data` and `write_through` are passed on. Accesses to peripherals and to the last 4 KB window of the SDRAM do not reach the cache, because the interconnect diverts them. The full layout of the path is in [dcache_axi.md](../bus/dcache_axi.md), and the contention for the AXI4 master between the cache and the core's direct access is in [CACHE_MASTER_SHARING.md](../bugs/CACHE_MASTER_SHARING.md).

For instructions, the memory side of the cache can go through a [mem_region_router](mem_region_router.md), which separates SDRAM from instructions and completes stores to the instruction memory with no effect. Instruction fetch uses the [icache](icache.md).

## 5. Verification

The tests are cocotb tests in `tests/python/unittests/cache`, registered in `tests/python/tests.json`. The formal proof is in `formal/dcache/` (see [blocks](../formal/blocks.md)).

| `tests.json` entry | Test module | What it covers |
| :--- | :--- | :--- |
| `DataCache` | [data_cache.py](../../../tests/python/unittests/cache/data_cache.py) | Write and read back, hit and miss latency, byte enables, stability of `o_ready` and `o_rdata`, eviction with write-back, random traffic, flush keeping the lines valid; compares the chip memory with a Python copy |
| `DataCacheWriteThrough` | [data_cache_write_through.py](../../../tests/python/unittests/cache/data_cache_write_through.py) | A store reaches the chip with no flush, a store miss does not bring the line in, a hit updates line and chip, random traffic |
| `DataCacheFlash` | [data_cache_flash.py](../../../tests/python/unittests/cache/data_cache_flash.py) | An instruction load is cached, a store never changes the instruction line, regions do not alias, an SDRAM store still updates the line, `i_bypass` on load and store, one miss pulse per line |
| `DataCacheRegion` | [data_cache_region.py](../../../tests/python/unittests/cache/data_cache_region.py) | Region invalidation in write-back mode: drops only the line of the region, a region of several lines with index wrap-around, a dirty line of the same index is kept, a region as big as the cache, a backwards region, a fill in progress inside the region does not validate the line |
| `DataCacheSmall` | [data_cache_small.py](../../../tests/python/unittests/cache/data_cache_small.py) | `size_bits` equal to 4096 with `write_through`, capacity of 32 lines and conflict at 512 bytes; uses only SDRAM addresses |
| `DataCacheWindow128` | [data_cache_window.py](../../../tests/python/unittests/cache/data_cache_window.py) | `window_bits` equal to 27: bit 26 is part of the tag, an eviction writes the line back to its own address and the last line of the 128 MiB hits |
| `DataCacheWriteBuffer` | [data_cache_write_buffer.py](../../../tests/python/unittests/cache/data_cache_write_buffer.py) | Store completes without waiting for the chip, load after a store sees the data, burst longer than the queue, random traffic with byte masks with the chip checked after each flush |
| `DataCacheScratch` | [data_cache_scratch.py](../../../tests/python/unittests/cache/data_cache_scratch.py) | Window access in the latency of a hit and without reaching the chip, byte enables and words without alias, neighbors of the window go through the cache |
| `DataCachePipe`, `DataCachePipeWriteBuffer`, `DataCachePipeHit2`, `DataCachePipeWriteBufferHit2` | [data_cache_hit1.py](../../../tests/python/unittests/cache/data_cache_hit1.py) | A model of the core pipeline (EX and MEM, bubbles, external stalls, right and wrong early address) drives the cache: the data of every load against a Python copy, one stall clock per hit, a load after a store to the same word and to another word, index conflicts, flush, the internal memory, and a flush with invalidate after the chip changed behind the cache; the four apply to `hit_latency` 1 and 2 |
| All `DataCache*Hit1` | The same test modules above, with `hit_latency` equal to 1. In `DataCacheHit1`, `DataCacheWriteThroughHit1`, `DataCacheWriteBufferHit1` and `DataCacheScratchHit1`, `i_addr_nx` receives the address one cycle before the request; in `DataCacheFlashHit1`, `DataCacheRegionHit1`, `DataCacheSmallHit1` and `DataCacheWindow128Hit1`, the test does not drive `i_addr_nx` |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
