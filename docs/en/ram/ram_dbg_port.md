# ram_dbg_port

🌐 [Português](../../pt-br/ram/ram_dbg_port.md) · [English](../../en/ram/ram_dbg_port.md)

## 1. Role of the component in the SoC

A chip with a single port, such as the [SRAM](sram_ctrl.md), has no entry for the host computer. This block sits between whoever uses the chip and the chip and gives the host the same path over JTAG that the [SDRAM](sdram_debug.md) has. The host loads a program and reads and writes the memory with the [debug master](sdram_dbg_master.md) and the JTAG shell of the SDRAM.

## 2. Interface

| Group | Ports | Role |
| :--- | :--- | :--- |
| Core | `i_addr`, `i_rden`, `i_wren`, `i_wdata`, `i_byteena`, `i_line`, `i_wdata_x`, `i_advance`, `o_ready`, `o_rdata`, `o_rdata_x` | The [data contract of the RAM chip](ram_chip.md) |
| Host | `i_dbg_req_tog`, `o_dbg_ack_tog`, `i_dbg_we`, `i_dbg_addr`, `i_dbg_wdata`, `i_dbg_be`, `o_dbg_rdata` | One word access per inversion of the request, with the word address counted from the start of the chip |
| Chip | `o_addr`, `o_rden`, `o_wren`, `o_wdata`, `o_byteena`, `o_line`, `o_wdata_x`, `o_advance`, `i_ready`, `i_rdata`, `i_rdata_x` | The same contract, on the side of the chip |
| Resets | `i_rst`, `i_cpu_rst` | The one of the block and the one of the core |

The generic `addr_bits` (default 23) is the number of bits of the word address of the debug master. The three sides use the same clock.

## 3. Behaviour

| Situation | Effect |
| :--- | :--- |
| Free chip and one request | The request is registered on the edge and reaches the chip on the next cycle |
| Both asking | The one not served last wins, the core the first time |
| Read of the host | The data the core sees does not change |
| Reset of the core | The host keeps being served, and an access of the core in flight ends by itself |

The reset of the block and the one of the chip must not depend on the reset of the core, so the program can be loaded with the core held.

## 4. Integration

With data and instructions in the same chip, the [ram_port_arbiter](ram_port_arbiter.md) joins both ports before this block. The hold request of the debug master is added to the reset of the core and enters `i_cpu_rst`. The JTAG shell uses an instance index of its own, different from the one of the SDRAM.

## 5. Verification

The `RamDbgPort` test checks both sides, the grant and a reset of the core in the middle of an access. The formal proof is in [blocks.md](../formal/blocks.md).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
