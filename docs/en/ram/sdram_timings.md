# SDRAM timings

## 1. The chip and the source

The DE0-CV carries a 512 Mbit (32M x 16) SDR SDRAM. The timings come from the AC characteristics table and the operating frequency and latency table of the ISSI IS42/45S16320D datasheet (Rev. B1, 02/14/2025), column `-7`, CAS latency 3. The part number printed on the chip of a given board should be confirmed against the `-7` grade.

## 2. Datasheet against the controller

| Parameter | Datasheet `-7`, CL3 | Constant in `sdram_pkg` | Cycles at 7 ns | Cycles at 10 ns |
| :--- | :--- | :--- | ---: | ---: |
| Clock period (tCK3) | 7 ns minimum | `T_CK_PS` = 7000 | 1 | 1 |
| ACTIVE to READ or WRITE (tRCD) | 15 ns, 3 cycles | `T_RCD_PS` = 15000 | 3 | 2 |
| PRECHARGE to ACTIVE (tRP) | 15 ns, 3 cycles | `T_RP_PS` = 15000 | 3 | 2 |
| ACTIVE to PRECHARGE (tRAS) | 37 ns minimum, 6 cycles | `T_RAS_PS` = 42000 | 6 | 5 |
| ACTIVE to ACTIVE, same bank, and REF to REF (tRC) | 60 ns, 9 cycles | `T_RC_PS` = 60000 and `T_RFC_PS` = 63000 | 9 | 6 (tRFC: 7) |
| Last write data to PRECHARGE (tDPL) | 14 ns, 2 cycles | `T_WR_PS` = 14000 | 2 | 2 |
| LOAD MODE REGISTER to any command (tMRD) | 14 ns, 2 cycles | `T_MRD_CK` = 2 | 2 | 2 |
| Refresh | 8192 cycles in 64 ms | `T_REFI_PS` = 7812500 | 1116 | 782 |
| Power-up wait before the first command | 100 us | `T_INIT_PS` = 200 us | |  |
| AUTO REFRESH commands at power-up | at least 2 | `INIT_REFRESHES` = 8 | |  |
| CAS latency | 3 up to 143 MHz, 2 up to 133 MHz (tCK2 of 7.5 ns) | `CAS_LATENCY` = 3 (default), `T_CK_CL2_PS` = 7500 | |  |

Every constant is equal to the datasheet value or more conservative. The cycle counts the controller derives from the constants equal the cycle counts of the datasheet's frequency and latency table for the `-7` grade at CL3 (tRCD 3, tRAS 6, tRP 3, tRC 9, tDPL 2, tMRD 2). The 10 ns column is the controller on the 100 MHz clock of the core: the cycle function rounds each time up at the 10 ns period, and since `T_CK_PS` does not enter the timing constants, no chip timing is violated.

## 3. Not covered by the table

1. Setup and hold of the inputs at the pins (tAS, tAH, tDS, tDH, tCMS, tCMH, all 1.5 ns setup and 0.8 ns hold) and the output access time (tAC3 = 5.4 ns) depend on the pin delays and the clock phase to the chip. The platform's PLL phase shift and the Quartus timing analysis cover them, not this package.
2. The spacing between ACTIVE commands of different banks (tRRD = 14 ns) is covered by the tRC interval the controller keeps between two ACTIVE commands of any bank, which is at least 6 cycles of 10 ns and 8 cycles of 7.5 ns, always above 14 ns.
3. The self-refresh and power-down parameters (tXSR, tDDE) are unused.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
