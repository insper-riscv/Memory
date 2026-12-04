# mem_range_decoder

🌐 [Português](../../pt-br/cache/mem_range_decoder.md) · [English](../../en/cache/mem_range_decoder.md)

## 1. Role of the component in the SoC

The range decoder makes several read memory chips look like a single one, in contiguous or loose address ranges. It sits between the FLASH port of the SoC and the chip controllers, and picks by address range which of them serves each request. The master and every slave use the contract of the [FLASH chip](../rom/flash_chip.md), so the SoC, the caches and the controllers do not change.

The block only reads. An arbiter between two masters, such as the [flash_arbiter](flash_arbiter.md), goes before it.

## 2. Interface

### 2.1. Generics

| Generic | Type | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `slaves` | positive | 2 | Number of slaves |
| `window_bits` | natural from 26 to 29 | 26 | Low address bits covered by the memory window |
| `base_kib` | natural | 4 | Start of the range of slave 0 inside the window, in KiB, with contiguous ranges |
| `bases_kib` | integer_vector | (0 => -1) | Start of each range inside the window, in KiB, one element per slave; the default, one negative element, keeps the ranges contiguous |
| `hole_wait` | natural from 0 to 15 | 0 | Extra cycles before the `o_ready` of a request outside every range (section 3.3) |
| `size_kib` | integer_vector | (1024, 1024) | Size of each range in KiB, one element per slave, slave 0 first |
| `late_rdata` | boolean_vector | (false, false) | Marks the late data slaves (section 3.4), one element per slave, slave 0 first |

With a single slave the vectors are written with named association, as in `(0 => 1024)`.

### 2.2. Master ports

| Port | Direction | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `i_clk` | input | 1 | Module clock |
| `i_rst` | input | 1 | Reset, active at 1 |
| `i_addr` | input | 32 | Byte address of the request |
| `i_rden` | input | 1 | Read request |
| `i_line` | input | 1 | Request for a line of four words |
| `i_advance` | input | 1 | The request was consumed in this cycle |
| `o_ready` | output | 1 | Request completed |
| `o_busy` | output | 1 | Some slave is busy |
| `o_rdata` | output | 32 | Word read (word 0 of the line) |
| `o_rdata_x` | output | 96 | Words 1 to 3 of the line read |

### 2.3. Slave ports

With $N$ slaves, bit or slice $i$ belongs to slave $i$.

| Port | Direction | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `o_s_addr` | output | 32 | Address of the request, the same for all |
| `o_s_line` | output | 1 | Line request, the same for all |
| `o_s_rden` | output | $N$ | Read request |
| `o_s_advance` | output | $N$ | The request was consumed |
| `i_s_ready` | input | $N$ | Request completed |
| `i_s_busy` | input | $N$ | Slave busy (default zeros) |
| `i_s_rdata` | input | $32N$ | Word read |
| `i_s_rdata_x` | input | $96N$ | Words 1 to 3 of the line read (default zeros) |

## 3. Behavior

### 3.1. Ranges

With $B$ equal to `base_kib`, $T_i$ the size of slave $i$ and $w$ equal to `window_bits`, address $A$ belongs to slave $i$ according to the expression below.

$$
K = \left\lfloor \frac{A \bmod 2^{w}}{1024} \right\rfloor, \qquad S_i = B + \sum_{j<i} T_j, \qquad S_i \le K < S_i + T_i
$$

The address bits from $w$ upward are ignored, because the same byte arrives by the map address or by the alias the caches use. Every range must fit in the window, which elaboration checks. A line of 16 bytes never crosses two ranges.

With `bases_kib`, $S_i$ is its element $i$ instead of the sum, and `base_kib` does not count. The ranges may come in any order and leave holes, and elaboration refuses two that overlap. An address in a hole is outside every range.

### 3.2. Address delivered to the slave

The address goes to the slaves unchanged. A controller that expects the offset inside its own chip receives it with the start of the range subtracted in the wiring, $A - 1024\,S_i$. This is the case of a second FLASH chip, which answers zero to whatever exceeds its size.

### 3.3. Transaction

| Moment | Effect |
| :--- | :--- |
| Cycle of the request | The slave of the range receives the read |
| Edge of the request | The chosen slave is registered and holds until the end, even if the address changes |
| Following cycles | `o_ready` repeats that of the chosen slave |
| Edge where `o_ready` and `i_advance` hold | The transaction ends and the next cycle may start another |

`o_ready` does not rise in the cycle of the request itself, so a slave cannot answer in it. As a result the address has no combinational path to `o_ready` or to the read data. A cache line is a single transaction, with the four words delivered together.

A request outside every range reaches no slave. `o_ready` rises in the cycle after the request, plus `hole_wait` cycles, stays at 1 until the advance, and the read data is zero.

A master that copies the line in the cycles after the advance, as the caches do, counts on the data not changing that soon, which a chip guarantees with its latency. A system whose program reaches addresses outside the ranges uses a `hole_wait` of 3, which keeps the previous data until the copy ends.

### 3.4. Read data

The master sees the data of the slave of the last completed request, and zero after reset. The exception is the `o_ready` cycle, in which the decoder reproduces what the chosen slave would do on its own.

| Slave | `late_rdata` | Data during `o_ready` |
| :--- | :--- | :--- |
| FLASH chip, [NOR FLASH](../rom/nor_flash_ctrl.md) | false | That of the request in progress |
| [SDRAM bridge](../ram/sdram_cpu_bridge.md) | true | That of the previous request, even from another slave |
| Outside every range | not applicable | Zero |

After the advance edge, the data is that of the completed request in all three cases.

### 3.5. Busy

`o_busy` is the or of `i_s_busy`.

## 4. Integration

The instance below joins two chips, the first of 1 MiB from 4 KiB and the second of 8 MiB, the latter with the SDRAM bridge.

```vhdl
u_range : entity work.mem_range_decoder
    generic map (
        slaves     => 2,
        base_kib   => 4,
        size_kib   => (1024, 8192),
        late_rdata => (false, true)
    )
```

The test system in [mem_range_system.vhd](../../../src/cache/SoC/sim/mem_range_system.vhd) wires the decoder to two FLASH chips of different latencies and to the SDRAM bridge, with the subtraction of section 3.2 on the second chip.

## 5. Verification

The tests are cocotb in `tests/python/unittests/cache`, registered in `tests/python/tests.json`. The formal proof is in [blocks.md](../formal/blocks.md).

| `tests.json` entry | Test module | What it covers |
| :--- | :--- | :--- |
| `MemRangeDecoder` | [mem_range_decoder.py](../../../tests/python/unittests/cache/mem_range_decoder.py) | Three slaves of different latencies, one of them late; boundaries and crossing of the ranges, requests outside all of them, alias, held `o_ready`, address that changes during the request and random traffic of lines and words |
| `MemRangeDecoderHoles` | the same | Three loose ranges, out of order and with holes, with a `hole_wait` of 3 |
| `MemRangeDecoderOne` | the same | A single slave, late |
| `MemRangeSystem` | [mem_range_system.py](../../../tests/python/unittests/cache/mem_range_system.py) | Sequential reading across the three memories, jumps between them and the latency of each one |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
