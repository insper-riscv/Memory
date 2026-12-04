# lut_ram

🌐 [Português](../../pt-br/block_ram/lut_ram.md) · [English](../../en/block_ram/lut_ram.md)

Memory that keeps its content in the logic of the FPGA instead of the blocks of RAM. The generics and port names are those of [block_ram](block_ram.md), so an instantiator can swap one for the other. It is inferred VHDL, with no vendor library.

## 1. Modes

| `operation_mode` | Ports that access it | How it is built |
| :--- | :--- | :--- |
| `"ROM"` | A reads | Look-up tables (ALUT or LE) |
| `"SINGLE_PORT"` | A reads and writes, with one enable per byte | MLAB or registers, by `ram_style` |
| `"DUAL_PORT"` | A reads, B reads and writes | Two copies of the content, written together, one for each read port |

Memory in logic has a single write port. The true dual-port mode of `block_ram` does not exist here and fails at elaboration, as does a write through port A in `"DUAL_PORT"` mode.

## 2. Generics

| Generic | Value |
| :--- | :--- |
| `word_count` | Words, always $2^{address\_width}$ |
| `address_width` | Bits of the word address |
| `data_width` | Bits of the word |
| `byte_lanes` | Bytes with an enable, single-port mode only |
| `init_file` | `.mif` file of the initial content, or `"UNUSED"` |
| `ram_style` | `"MLAB, no_rw_check"` or `"logic"`, in the modes with a write |

## 3. Behaviour

| Situation | Behaviour |
| :--- | :--- |
| Read | The rising edge captures the address and the word appears one cycle later |
| Read disabled | The output keeps its value |
| Read in the cycle of a write to the same address | Undefined word |
| Power-up without `init_file` | Content is zero |
| Power-up with `init_file` | Content of the file |

With `byte_lanes` above 1 the memory takes no `init_file`.

## 4. Families

| Memory | With MLAB (Cyclone V) | Without MLAB (Cyclone IV E, MAX 10) |
| :--- | :--- | :--- |
| ROM | Look-up tables, with the content | Look-up tables, with the content |
| RAM without initial content | MLAB | One register per bit |
| RAM with initial content | MLAB | Refused at elaboration |

Registers do not take the content of a file in the Quartus. The content is out of reach of the In-System Memory Content Editor, which only rewrites blocks of RAM.

The 5CEBA4 has 484 MLAB blocks. Every 8 words of a memory with a write take the equivalent of one block, both with four byte lanes and in the two-read mode, so a memory of 8 KiB uses 256 blocks and one of 16 KiB does not fit.

## 5. Verification

The `LutRamRom`, `LutRamSingle`, `LutRamRegisters` and `LutRamDual` tests simulate the modes in GHDL, which reads the `.mif` file with the reader of the ASIC models. A simulation also analyses the package of that reader, from the `asic_macro_models` component, which synthesis ignores.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
