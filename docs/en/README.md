# Documentation

🌐 [Português](../pt-br/README.md) · [English](../en/README.md)

One document per block or subject. For the overview, see the [README](../../README.en.md).

## 1. Contracts and chips

| Document | Subject |
| :--- | :--- |
| [Memory contract](contracts/contrato-de-memoria.md) | Pins, timing, clock and width a memory meets. |
| [Chip catalog](chips/catalogo.md) | The YAML files with the timings of each chip. |

## 2. Internal memory

| Document | Subject |
| :--- | :--- |
| [`block_ram`](block_ram/block_ram.md) | Block memory, with versions for Intel FPGA and ASIC. |
| [`lut_ram`](block_ram/lut_ram.md) | Memory in logic, with the same ports as `block_ram`. |
| [`boot_memory`](rom/boot_memory.md) | Boot memory, 4 KB by default. |
| [`flash`](rom/flash.md) | Internal instruction memory, dual port. |
| [`lut_flash`](rom/lut_flash.md) | Internal instruction memory kept in logic. |
| [`ram`](ram/ram.md) | Internal data memory, 256 KB by default. |
| [`onchip_ram_port`](ram/onchip_ram_port.md) | Lets the internal data memory sit behind a cache. |
| [ASIC `block_ram`](block_ram/block_ram_asic.md) | ROM and SRAM macros in place of the FPGA. |
| [`flash_store`](rom/flash_store.md) | Storage that sits behind `flash_chip`. |

## 3. SDRAM

| Document | Subject |
| :--- | :--- |
| [`sdram_ctrl`](ram/sdram_ctrl.md) | SDRAM controller, with geometry set by generics. |
| [`sdram_cpu_bridge`](ram/sdram_cpu_bridge.md) | Carries a core access to the controller clock. |
| [`sdram_arbiter`](ram/sdram_arbiter.md) | Shares the controller among data, instructions and debug. |
| [`sdram_jtag_core`](ram/sdram_jtag_core.md) | Receives the host debug commands over JTAG. |
| [`sdram_dbg_master`](ram/sdram_dbg_master.md) | Runs those commands on the SDRAM. |
| [`sdram_bist`](ram/sdram_bist.md) | Self-test that drives the controller without the core. |
| [`sdram_pkg`](ram/sdram_pkg.md) | Chip geometry, timings and commands. |
| [Timings](ram/sdram_timings.md) | Where each timing comes from in the datasheet. |
| [Line requests](ram/sdram_line.md) | How four words move at once. |
| [Sub-word reads](ram/sdram_subword_read.md) | Byte and halfword on a 16-bit chip. |
| [Clock crossing](ram/sdram_clock_crossing.md) | How a request crosses between the two clocks. |
| [Debug port](ram/sdram_debug.md) | Host access to SDRAM while the core runs. |
| [JTAG protocol](ram/sdram_jtag_protocol.md) | What the host sends and receives. |

## 4. SRAM and single-port chips

| Document | Subject |
| :--- | :--- |
| [`sram_ctrl`](ram/sram_ctrl.md) | Controller for 16-bit asynchronous SRAM. |
| [`ram_port_arbiter`](ram/ram_port_arbiter.md) | Shares a single-port chip between data and instructions. |
| [`ram_dbg_port`](ram/ram_dbg_port.md) | Gives the host access to a single-port chip. |
| [`ram_pkg`](ram/ram_pkg.md) | Translates an address into the chip window. |

## 5. Flash

| Document | Subject |
| :--- | :--- |
| [`flash_loader`](rom/flash_loader.md) | Writes the internal instruction memory over JTAG. |
| [`nor_flash_ctrl`](rom/nor_flash_ctrl.md) | Parallel NOR flash controller: reads, programs and erases. |
| [`epcs_ctrl`](rom/epcs_ctrl.md) | Reads the EPCS serial flash and writes its user region. |
| [`epcs_xip`](rom/epcs_xip.md) | Fetches instructions straight from the EPCS flash. |
| [`max10_flash`](rom/max10_flash.md) | Reads, programs and erases the MAX 10 internal flash. |
| [`max10_xip`](rom/max10_xip.md) | Fetches instructions straight from the MAX 10 flash. |
| [`flash_jtag_core`](rom/flash_jtag_core.md) | JTAG port of the loader. |
| [`chip_timing_pkg`](rom/chip_timing_pkg.md) | NOR flash and SRAM timings. |

## 6. Caches and routing

| Document | Subject |
| :--- | :--- |
| [`icache`](cache/icache.md) | Direct-mapped instruction cache. |
| [`dcache`](cache/dcache.md) | Direct-mapped data cache. |
| [`ifetch_bridge`](cache/ifetch_bridge.md) | Fetches instructions from external memory without a cache. |
| [`mem_region_router`](cache/mem_region_router.md) | Sends each request to flash or SDRAM. |
| [`mem_range_decoder`](cache/mem_range_decoder.md) | Joins several memory chips as address ranges. |
| [`flash_arbiter`](cache/flash_arbiter.md) | Shares the flash chip between two masters. |
| [`cache_pkg`](cache/cache_pkg.md) | Functions shared by the caches and the router. |

## 7. Bus bridges

| Document | Subject |
| :--- | :--- |
| [`axi_master_bridge`](barramento/axi_master_bridge.md) | Turns a core access into AXI4 transactions. |
| [`axi_slave_word_bridge`](barramento/axi_slave_word_bridge.md) | Puts a memory behind an AXI4 slave. |
| [Data cache and AXI4](barramento/dcache_axi.md) | Overview of the whole path and how to verify it. |
| [Decisions](barramento/dcache_axi_decisions.md) | Why the cache and the bus look like this. |

## 8. Simulation models and support

| Document | Subject |
| :--- | :--- |
| [`ram_simulation`](ram/ram_simulation.md) | Model of the internal data memory. |
| [`rom_simulation`](rom/rom_simulation.md) | ROM model with two read ports. |
| [`flash_simulation`](rom/flash_simulation.md) | Model of the internal instruction memory. |
| [`ram_chip`](ram/ram_chip.md) | External memory model with configurable latency. |
| [`flash_chip`](rom/flash_chip.md) | Read-only flash chip model. |
| [`flash_cmd_port`](rom/flash_cmd_port.md) | Erase, program and protect commands of the model. |
| [`sdram_model`](ram/sdram_model.md) | Model that fails on SDRAM chip violations. |
| [`sram_model`](ram/sram_model.md) | Model that checks SRAM timings. |
| [`nor_flash_model`](rom/nor_flash_model.md) | Model that checks NOR flash timings. |
| [`latency_counter`](latency/latency_counter.md) | Latency counting used by models and controllers. |
| [`sim_util_pkg`](sim/sim_util_pkg.md) | Utilities shared by the models. |

## 9. Formal proofs

| Document | Subject |
| :--- | :--- |
| [SDRAM arbiter](formal/formal.md) | The proof flow and the arbiter properties. |
| [Other blocks](formal/blocks.md) | What the other proofs guarantee. |

## 10. Bugs and pitfalls

| Document | Subject |
| :--- | :--- |
| [AXI4 byte store](bugs/AXI_UNALIGNED_BYTE_STORE.md) | Unaligned address rejected by the slave. |
| [Host coherence](bugs/CACHE_HOST_COHERENCE.md) | Write-back cache hiding results. |
| [Shared AXI4 master](bugs/CACHE_MASTER_SHARING.md) | Cache and core on the same master. |
| [24-bit count](bugs/FILL_COUNT_24_BITS.md) | Full SDRAM fill read as empty. |
| [JTAG status poll](bugs/JTAG_STATUS_POLL.md) | A query that started another command. |
| [VHDL on Quartus](bugs/QUARTUS_VHDL_SUBSET.md) | Code GHDL accepts and Quartus rejects. |
| [SDRAM model reset](bugs/SDRAM_MODEL_RESET_COMMAND.md) | Command rejected on the reset edge. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).
