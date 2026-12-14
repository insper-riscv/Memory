# ram_port_arbiter

🌐 [Português](../../pt-br/ram/ram_port_arbiter.md) · [English](../../en/ram/ram_port_arbiter.md)

## 1. Role of the component in the SoC

The SoC reaches the external data memory through two ports, the data one and the instruction fetch one. This arbiter lets a chip with a single port, such as the [SRAM](sram_ctrl.md) or the [emulated block RAM](onchip_ram_port.md), serve both. The [SDRAM](sdram_arbiter.md) and the [simulation chip](ram_chip.md) already have both ports and do not go through it.

## 2. Interface

The block has no generics. Master A is the data port and master B the instruction port.

| Group | Ports | Kind of request |
| :--- | :--- | :--- |
| Master A | `i_a_addr`, `i_a_rden`, `i_a_wren`, `i_a_wdata`, `i_a_byteena`, `i_a_line`, `i_a_wdata_x`, `i_a_advance`, `o_a_ready`, `o_a_rdata`, `o_a_rdata_x` | Read and write, of a word or of a line |
| Master B | `i_b_addr`, `i_b_rden`, `i_b_line`, `i_b_advance`, `o_b_ready`, `o_b_rdata`, `o_b_rdata_x` | Read only |
| Chip | `o_addr`, `o_rden`, `o_wren`, `o_wdata`, `o_byteena`, `o_line`, `o_wdata_x`, `o_advance`, `i_ready`, `i_rdata`, `i_rdata_x` | The same contract, on the chip side |

## 3. Behavior

### 3.1. Contract

Each master sees the [data contract of the RAM chip](ram_chip.md). The request stays on the bus until ready, ready is a level until the advance and the read data changes only on the advance edge of a read. The chip must drop ready in the cycle after the advance, as the RAM chips of the repository do.

### 3.2. Grant

| Situation | Effect |
| :--- | :--- |
| Chip free and one request | The master becomes owner on the edge, and the chip sees the request in the next cycle |
| Chip free and both asking | The one not served last wins, A the first time |
| Owner in an access | Nothing interrupts it |
| Chip ready together with the advance of the owner | The chip becomes free |

Each access takes one cycle more than on the chip alone. A request waits at most its own access and one of the other master.

### 3.3. Read data

The chip has a single read register, which the access of the other master changes. Each master has its own register, and the data it sees changes only at the end of one of its reads. A write does not change it.

## 4. Integration

Behind one [range decoder](../cache/mem_range_decoder.md) per port, each single port chip has its own arbiter. The test system in [dmem_range_system.vhd](../../../src/RAM/SoC/sim/dmem_range_system.vhd) shows the wiring with the SRAM and with the emulated RAM. The byte enables of words 1 to 3 of a line go fixed to the chip, because the RAM port of the SoC does not have them.

## 5. Verification

The `RamPortArbiter` test checks the grant and the data of each master. The `DmemRangeSystem` and `DmemRangeSystemSlow` tests of `tests/python/tests.json` exercise the arbiter with the SRAM and with the emulated RAM. The formal proof is in [blocks.md](../formal/blocks.md).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
