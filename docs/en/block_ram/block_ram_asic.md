# block_ram (ASIC)

🌐 [Português](../../pt-br/block_ram/block_ram_asic.md) · [English](../../en/block_ram/block_ram_asic.md)

Version of [block_ram](block_ram.md) for the ASIC target. The entity is the same, so the BOOT_MEMORY and the instruction and data memories do not change; the architecture replaces the FPGA megafunction with the memory macros the ASIC flow provides.

## 1. Choice of macros

| `operation_mode` | `init_file` | Macros |
| :--- | :--- | :--- |
| `"SINGLE_PORT"` | a file | one `rom_1r` |
| `"SINGLE_PORT"` | `"UNUSED"` | one `sram_1rw` |
| `"BIDIR_DUAL_PORT"` | a file | two `rom_1r` with the same content |
| `"BIDIR_DUAL_PORT"` | `"UNUSED"` | one `sram_2rw` |

A memory with initial content is a mask ROM, and the write inputs are ignored; initial content with byte enables fails at elaboration. In the dual-port ROM each port reads its own copy, so the area of the instruction memory is twice its content.

The macros are instantiated by `component` and have no architecture in the synthesis list. Synthesis keeps them in the netlist as black boxes, with the generics as parameters.

## 2. Interface of the macros

| Macro | Generics | Ports |
| :--- | :--- | :--- |
| `rom_1r` | `word_count`, `address_width`, `data_width`, `init_file` | `i_clk`, `i_address`, `i_rden`, `o_q` |
| `sram_1rw` | `word_count`, `address_width`, `data_width`, `byte_lanes` | `i_clk`, `i_address`, `i_byteena`, `i_data`, `i_rden`, `i_wren`, `o_q` |
| `sram_2rw` | `word_count`, `address_width`, `data_width` | `i_clk_a`, `i_address_a`, `i_data_a`, `i_rden_a`, `i_wren_a`, `o_q_a` and the same of port B |

`init_file` identifies the content the mask holds.

## 3. Behaviour contract

The models in `src/block_ram/asic/sim/` define what the real macro has to meet.

| Case | Behaviour |
| :--- | :--- |
| Read | The rising edge captures the address and the word comes out one cycle later |
| `i_rden` at `'0'` | The output keeps its value |
| Write cycle | Writes the enabled bytes; the output is not guaranteed, there is no write-through |
| Power-up of a SRAM | Undefined content |
| Power-up of a ROM | The content of the `.mif` file named `init_file` |

The contract asks for neither write-through nor initial SRAM content. The FPGA `block_ram` returns the new data on a simultaneous read and write, but the core decodes load and store in different instructions and never enables both in the same cycle, and the model warns if that happens. The software copies `.data` and clears `.bss` before using them.

## 4. Verification

The tests `BlockRamAsicRom`, `BlockRamAsicSram` and `BlockRamAsicDual` simulate the architecture over the models.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
