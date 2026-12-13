# Memory chip catalog

## 1. Purpose

The `chips/` folder keeps one file per memory chip that some board carries. The controller that owns the timings lives in this repository, so the chip data lives here too, without depending on the repository that chooses the board. The Tools reads the folder with the `board_schema` module and checks it with the `check-boards` command.

## 2. Fields

| Field | Meaning |
| :--- | :--- |
| `chip` | Name, equal to the file name |
| `extends` | Optional, name of another chip whose fields this one inherits and overrides |
| `kind` | `sdram`, `sram`, `nor` or `serial_flash` |
| `organization` | `words` and `width`, and for the SDRAM also `banks`, `row_bits` and `col_bits` |
| `cas_latency` | Column latency of the SDRAM |
| `tck_cl2_ps` | Optional, shortest SDRAM clock period with CAS latency 2, in picoseconds |
| `timing` | Timings with the datasheet names, in picoseconds when the name ends in `_ps`; in the serial flash, `max_spi_mhz`, `read_spi_mhz` and `fast_read_spi_mhz` are the SPI clock ceilings in MHz, general, of the READ instruction and of FAST_READ (the `clk_div` of `epcs_xip` is chosen from them) |
| `io_timing` | Setup, hold and access times of the pins, in nanoseconds, used in the `.sdc` |
| `sector_bytes`, `boot_sector_bytes` | Erase sector of the FLASH |
| `max_mhz` | Clock ceiling of the grade |
| `source` | `datasheet` or `inferido` |

## 3. Chips in the catalog

| Chip | Kind | Capacity | Origin of the values |
| :--- | :--- | ---: | :--- |
| `IS42S16320D-7` | `sdram` | 64 MiB | Datasheet; values of the DE0-CV controller |
| `IS42S16320B-7` | `sdram` | 64 MiB per chip | Inherits `IS42S16320D-7`; inferred |
| `IS42S16160B-7` | `sdram` | 32 MiB | ISSI datasheet, `-7` column (the identification of the chip on the DE0-Nano is inferred) |
| `AS4C4M16SA-7BCN` | `sdram` | 8 MiB | Part and organization by the schematic; timings inferred from the `-7` series |
| `IS61WV102416BLL-10` | `sram` | 2 MiB | Inferred |
| `S29GL064N90` | `nor` | 8 MiB | Inferred; part suffix not verified |
| `EPCS64` | `serial_flash` | 8 MiB | Inferred |
| `W25Q16DV` | `serial_flash` | 2 MiB | Inferred; part confirmed by the schematic |

The SDRAM capacity of a board is the chip capacity times the number of chips in parallel. The internal flash of the MAX 10 is part of the device and has no file in the folder.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
