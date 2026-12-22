# Memory

🌐 [Português](README.md) · [English](README.en.md)

Memories, caches and bus bridges of the RV32 RISC-V SoC, written in VHDL.
The core, the peripherals and the top levels live in other [insper-riscv](https://github.com/insper-riscv) repositories.

## 1. What is in the repository

Sources live in `src/`. The `SoC/` folders hold portable VHDL, and target-specific code is kept apart.

### 1.1. FPGA or ASIC internal memory

| Block | What it does |
| :--- | :--- |
| [`block_ram`](docs/en/block_ram/block_ram.md) | Block memory, with versions for Intel FPGA and ASIC. |
| [`lut_ram`](docs/en/block_ram/lut_ram.md) | Memory in logic, with the same ports as `block_ram`. |
| [`boot_memory`](docs/en/rom/boot_memory.md) | Boot memory, 4 KB by default. |
| [`flash`](docs/en/rom/flash.md) | Internal instruction memory, dual port. |
| [`lut_flash`](docs/en/rom/lut_flash.md) | Internal instruction memory kept in logic. |
| [`flash_store`](docs/en/rom/flash_store.md) | Internal storage of the emulated flash chip. |
| [`ram`](docs/en/ram/ram.md) | Internal data memory, 256 KB by default. |
| [`onchip_ram_port`](docs/en/ram/onchip_ram_port.md) | Lets the internal data memory sit behind a cache. |

### 1.2. SDRAM

| Block | What it does |
| :--- | :--- |
| [`sdram_ctrl`](docs/en/ram/sdram_ctrl.md) | SDRAM controller, with geometry set by generics. |
| [`sdram_cpu_bridge`](docs/en/ram/sdram_cpu_bridge.md) | Carries a core access to the controller clock. |
| [`sdram_arbiter`](docs/en/ram/sdram_arbiter.md) | Shares the controller among data, instructions and debug. |
| [`sdram_jtag_core`](docs/en/ram/sdram_jtag_core.md) | Receives the host debug commands over JTAG. |
| [`sdram_dbg_master`](docs/en/ram/sdram_dbg_master.md) | Runs those commands on the SDRAM. |
| [`sdram_bist`](docs/en/ram/sdram_bist.md) | Self-test that drives the controller without the core. |

### 1.3. SRAM and single-port chips

| Block | What it does |
| :--- | :--- |
| [`sram_ctrl`](docs/en/ram/sram_ctrl.md) | Controller for 16-bit asynchronous SRAM. |
| [`ram_port_arbiter`](docs/en/ram/ram_port_arbiter.md) | Shares a single-port chip between data and instructions. |
| [`ram_dbg_port`](docs/en/ram/ram_dbg_port.md) | Gives the host access to a single-port chip. |

### 1.4. Flash

| Block | What it does |
| :--- | :--- |
| [`flash_loader`](docs/en/rom/flash_loader.md) | Writes the internal instruction memory over JTAG. |
| [`nor_flash_ctrl`](docs/en/rom/nor_flash_ctrl.md) | Parallel NOR flash controller: reads, programs and erases. |
| [`epcs_ctrl`](docs/en/rom/epcs_ctrl.md) | Reads the EPCS serial flash and writes its user region. |
| [`epcs_xip`](docs/en/rom/epcs_xip.md) | Fetches instructions straight from the EPCS flash. |
| [`max10_flash`](docs/en/rom/max10_flash.md) | Reads, programs and erases the MAX 10 internal flash. |
| [`max10_xip`](docs/en/rom/max10_xip.md) | Fetches instructions straight from the MAX 10 flash. |

### 1.5. Caches and routing

| Block | What it does |
| :--- | :--- |
| [`icache`](docs/en/cache/icache.md) | Direct-mapped instruction cache. |
| [`dcache`](docs/en/cache/dcache.md) | Direct-mapped data cache. |
| [`ifetch_bridge`](docs/en/cache/ifetch_bridge.md) | Fetches instructions from external memory without a cache. |
| [`mem_region_router`](docs/en/cache/mem_region_router.md) | Sends each request to flash or SDRAM. |
| [`mem_range_decoder`](docs/en/cache/mem_range_decoder.md) | Joins several memory chips as address ranges. |
| [`flash_arbiter`](docs/en/cache/flash_arbiter.md) | Shares the flash chip between two masters. |
| [`flash_chip`](docs/en/rom/flash_chip.md) | Read-only model of the external flash chip, with configurable latency. |
| [`flash_cmd_port`](docs/en/rom/flash_cmd_port.md) | Command port (erase, program, protect) of the flash chip model. |
| [`latency_counter`](docs/en/latency/latency_counter.md) | Counts the latency of the emulated memory models. |

### 1.6. Bus bridges

| Block | What it does |
| :--- | :--- |
| [`axi_master_bridge`](docs/en/bus/axi_master_bridge.md) | Turns a core access into AXI4 transactions. |
| [`axi_slave_word_bridge`](docs/en/bus/axi_slave_word_bridge.md) | Puts a memory behind an AXI4 slave. |

### 1.7. Simulation and verification

| Path | Contents |
| :--- | :--- |
| `src/**/sim/` | Chip models and test systems. |
| `tests/` | Tests in cocotb and VHDL. |
| `formal/` | Formal proofs, one folder per block. |
| `chips/` | One YAML file per chip, with its timings. |

## 2. How to use and test

```bash
git clone --recurse-submodules https://github.com/insper-riscv/Memory.git
cd Memory
docker run --rm -v "$PWD:/workspace" -w /workspace ghcr.io/insper-riscv/ci-vhdl:latest \
  bash -c "uv sync && make check && make test && make paths && make formal"
```

The image comes from [Infra](https://github.com/insper-riscv/Infra) and ships the tools.

| Command | What it does |
| :--- | :--- |
| `make check` | Analyzes the VHDL with GHDL and checks the chip timings. |
| `make test` | Runs the cocotb tests; `TEST=RAM` picks a single one. |
| `make paths` | Checks `paths.yaml` and the repository tree. |
| `make formal` | Runs the formal proofs; `FORMAL_ENGINE` picks the solver. |

`make check` leaves out the Quartus IPs, which need the `altera_mf` library.
The hardware top-level simulation in [Tests](https://github.com/insper-riscv/Tests) covers them.

## 3. Where to start

| I want to | Read |
| :--- | :--- |
| Connect a memory to my design | [Memory contract](docs/en/contracts/contrato-de-memoria.md) |
| Understand the data cache and AXI4 | [Data cache and bus](docs/en/bus/dcache_axi.md) |
| Find the document of a block | [Documentation index](docs/en/README.md) |
| Contribute | [Contribution guide](CONTRIBUTING.en.md) |

Authors are in [AUTHORS.en.md](AUTHORS.en.md) and citation data in [CITATION.cff](CITATION.cff).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](LICENSE).
