# lut_flash

🌐 [Português](../../pt-br/rom/lut_flash.md) · [English](../../en/rom/lut_flash.md)

Dual-port internal instruction memory that keeps its content in the logic of the FPGA instead of the blocks of RAM. The ports and the read behavior are those of [flash](flash.md), so the top swaps one for the other without changing the wiring.

## 1. Role of the component in the SoC

Port A serves the instruction fetch stage. Port B serves the MEM stage, which reads the memory as data, and the [flash_loader](flash_loader.md), which writes it while the core is halted. The initial content is that of the `.mif` file, written into the bitstream.

## 2. Interface

### 2.1. Generics

| Generic | Type | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `size_bytes` | `positive` | 32768 | Size in bytes, a power of two |
| `init_file` | `string` | `./init.mif` | `.mif` file of the initial content |
| `ram_style` | `string` | `MLAB, no_rw_check` | `MLAB, no_rw_check` picks the memory with writes, and `logic` picks two ROMs |

### 2.2. Ports

The ports are those of [flash](flash.md), with the same name, width and default.

## 3. Behavior

| `ram_style` | Construction | Write through port B | Families |
| :--- | :--- | :--- | :--- |
| `MLAB, no_rw_check` | Two-read [lut_ram](../block_ram/lut_ram.md), written through port B | Takes effect and is read on both ports | With MLAB (Cyclone V) |
| `logic` | Two ROMs of the [lut_ram](../block_ram/lut_ram.md), one per read port | Ignored | Without MLAB (Cyclone IV E, MAX 10) |

Registers do not take the content of a file in Quartus, so without MLAB the content only changes by generating the bitstream again, and the JTAG loader does not rewrite it. With MLAB the loader rewrites the content, but the In-System Memory Content Editor does not reach this memory, which it only sees in blocks of RAM.

The read is synchronous with no output register on both ports: the address is captured on the clock edge of the port and the word shows on the output right after it.

## 4. Verification

The `LutFlash` and `LutFlashRegisters` tests simulate both styles in GHDL. The first checks the initial content on both ports and the port B write read through port A. The second checks the initial content and that the port B write does not change it.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
