# sdram_cpu_bridge

## 1. Role of the component in the SoC

Bridge between the core's memory stage, on the core clock, and the toggle request of the SDRAM controller, on another clock. The bridge receives a word or line access, stores the fields in a register, requests the access by flipping a toggle and returns to the core a ready signal that stays high until the pipeline advances. The read data changes only on the edge where the pipeline advances, because the load still in the write-back stage reads the previous value until then.

The same bridge serves the data path and the instruction path, in two instances. The line access moves the four words of a cache line, as described in [sdram_line.md](sdram_line.md). The byte selection of a load and the generation of the enables of a store happen in the core, as [sdram_subword_read.md](sdram_subword_read.md) explains.

With the `early_rdata` generic, the read word shows already in the ready cycle, as in a FLASH chip, and stays after the advance. The instruction instance needs it when the SoC has no instruction cache, because the fetch without a cache takes the word on the same edge that consumes the answer.

## 2. Interface

### 2.1. Core side

| Port | Dir. | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `i_clk_cpu` | in | 1 | core clock |
| `i_rst_cpu` | in | 1 | core-side reset, active at `'1'` |
| `i_addr` | in | 32 | byte address of the access |
| `i_wdata` | in | 32 | write data (word 0) |
| `i_byteena` | in | 4 | byte enables of the write, one bit per byte |
| `i_rden` | in | 1 | read request |
| `i_wren` | in | 1 | write request |
| `i_mem_advance` | in | 1 | the pipeline advanced in this cycle, and the access in progress may complete |
| `o_ready` | out | 1 | access complete, with valid read data |
| `o_rdata` | out | 32 | read data (word 0) |
| `i_line` | in | 1 | line access of four words (default `'0'`) |
| `i_wdata_x` | in | 96 | words 1 to 3 of the write data, word 1 in the lowest bits (default zero) |
| `i_byteena_x` | in | 12 | byte enables of words 1 to 3 (default zero) |
| `o_rdata_x` | out | 96 | words 1 to 3 of the read data |

### 2.2. Controller side

The generics of the bridge describe the chip and the window of the region inside it.

| Generic | Type | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `addr_bits` | natural | 24 | width of the 32-bit word address of the chip, 25 with the 32-bit chip of the DE2-115 |
| `fixed_msb` | `std_logic` | `'U'` | `'0'` or `'1'` forces the most significant bit of the chip word address, and the bridge reaches only the chosen half; any other value leaves the bit as it came from the core |
| `word_offset` | natural | 0 | constant offset, in 32-bit words, added to the address after the fixed bit, modulo $2^{\text{addr\_bits}}$; 0 generates no adder |
| `early_rdata` | boolean | false | with `true`, the word of a finished read shows on `o_rdata` together with `o_ready`, and not only on the edge of the advance |

| Port | Dir. | Width | Meaning |
| :--- | :--- | ---: | :--- |
| `o_req_tog` | out | 1 | each flip is a new request |
| `i_ack_tog` | in | 1 | acknowledge toggle of the controller, synchronized inside the bridge |
| `i_init_done` | in | 1 | the SDRAM initialization finished, synchronized inside the bridge |
| `o_c_we` | out | 1 | write (`'1'`) or read (`'0'`) |
| `o_c_addr` | out | `addr_bits` | word address in the chip: bits `addr_bits` + 1 to 2 of `i_addr` with the window of section 3.2 |
| `o_c_wdata` | out | 32 | write data |
| `o_c_be` | out | 4 | byte enables |
| `i_c_rdata` | in | 32 | read data |
| `o_c_line` | out | 1 | line access |
| `o_c_wdata_x` | out | 96 | words 1 to 3 of the write data |
| `o_c_be_x` | out | 12 | byte enables of words 1 to 3 |
| `i_c_rdata_x` | in | 96 | words 1 to 3 of the read data |

## 3. Behavior

### 3.1. State machine

| State | Action | Exit to the next state |
| :--- | :--- | :--- |
| `ST_IDLE` | with `i_rden` or `i_wren` at `'1'` and the synchronized initialization at `'1'`, copies the access fields to the output registers, flips `o_req_tog` and goes to `ST_WAIT` | request accepted |
| `ST_WAIT` | waits for the synchronized acknowledge toggle to equal `o_req_tog` and stores the read data | acknowledge received |
| `ST_DONE` | keeps `o_ready` at `'1'` until `i_mem_advance` | pipeline advance, which goes back to `ST_IDLE` |

At the advance of a read, the stored data goes to `o_rdata` and `o_rdata_x`. At the advance of a write those outputs do not change. If `i_rden` and `i_wren` are `'1'` together, the access is a write. After the advance the bridge returns to the idle state and accepts, on the next edge, the access that is on the inputs.

### 3.2. Address and window in the chip

The address sent to the controller is the word address of the core, with the most significant bit forced by `fixed_msb` and added to `word_offset`:

$$
a = \text{i\_addr}[\text{addr\_bits}+1:2]
$$

$$
\text{o\_c\_addr} = \left(a \text{ with the most significant bit set to } \text{fixed\_msb} + \text{word\_offset}\right) \bmod 2^{\text{addr\_bits}}
$$

With the defaults (`'U'` and 0) $\text{o\_c\_addr} = \text{i\_addr}[\text{addr\_bits}+1:2]$, with no logic in the address path. The size of each region in the chip comes from the platform map, and one SDRAM serves two regions of any size. In the 64 MiB SDRAM of the DE0-CV (1 MiB is $2^{18}$ words), the instruction region takes the start of the chip, with the same address the core uses, and the data region comes after it:

| Instruction / data split | Instruction bridge | Data bridge |
| :--- | :--- | :--- |
| 32 MiB / 32 MiB | `fixed_msb` `'0'`, `word_offset` 0 | `fixed_msb` `'1'`, `word_offset` 0 |
| 16 MiB / 48 MiB | defaults | `word_offset` 4194304 (16 MiB) |
| 48 MiB / 16 MiB | defaults | `word_offset` 12582912 (48 MiB) |

With `fixed_msb` forced the bridge reaches only the chosen half, by construction, whatever the core address. With `word_offset` the window holds as long as the region router hands the bridge only addresses of its region.

The two low bits of the core address select the byte inside the word and do not go to the controller. The bits above `addr_bits + 1` are not used: with `addr_bits` equal to 24 (the default), the word address covers the 64 MB of the chip, and with 25 it covers the 128 MiB of the two chips of the DE2-115. In a line access, the controller also ignores the two low bits of the word address and uses the aligned 16-byte line that contains the address.

### 3.3. Clock crossing

The acknowledge toggle and the end-of-initialization signal each cross a two-flip-flop synchronizer. The request buses change on the same edge that flips `o_req_tog` and stay stable until the acknowledge. The controller samples them only after seeing the flip, so they need only a delay constraint shorter than the synchronizer latency, and not synchronizers of their own.

### 3.4. Latency

The counts use $e$ as the first edge of the controller clock that samples the flip of `o_req_tog`, with the controller idle and no refresh pending. The arbiter picks the request at $e+2$, the controller decides the ACTIVE at $e+3$, and the arbiter acknowledges the master after the controller response.

| Access | Edge at which the arbiter flips the acknowledge, counted from $e$ |
| :--- | ---: |
| word read | 13 |
| word write | 8 |
| line read | 19 |
| line write | 14 |

After that the acknowledge crosses the synchronizer back to the core clock, and the bridge still spends one core edge to change from `ST_WAIT` to `ST_DONE`. The values of each controller access are in [sdram_ctrl](sdram_ctrl.md) and those of the arbiter in [sdram_arbiter](sdram_arbiter.md).

## 4. Integration

| Instance | Arbiter master | Notes |
| :--- | :--- | :--- |
| `inst_bridge` in `sdram_system` | A, the data path | full read, write and line |
| `inst_ibridge` in `sdram_system` | I, the instruction path | `i_wren` and the write data fixed at zero, so it only reads |

The two instances of `sdram_system` take the window through generics of their own (`data_fixed_msb`, `data_word_offset`, `ins_fixed_msb` and `ins_word_offset`).

The bridge and the arbiter sit on the bus path. External memory (SDRAM, SRAM and real external FLASH) is read by the core through the bus, which the platform map declares with `on_bus: true`, and only dedicated-port memory (`on_bus: false`) is read straight from the core port without going through them. The instruction bridge does not assume what lies beyond it: it serves the instruction and constant reads of the FLASH face and any other read master that follows the contract of section 1, such as the instruction port that reaches the data RAM.

The other bridges of the repository follow the same core-side contract, among them the AXI master bridge, the data cache and the external RAM model.

The synchronizer comes from Common-Components (`src/common/src/synchronizer.vhd`). The end of initialization used to release accesses is the controller's `o_init_done`.

## 5. Verification

| `tests.json` entry | Test module | What it exercises in the bridge |
| :--- | :--- | :--- |
| `SdramSystem` | [sdram_system.py](../../../tests/python/unittests/ram/sdram_system.py) | write and read with every byte-enable mask, read data that changes only when the pipeline advances (pipeline held for extra cycles after ready), core and controller clocks in different relations (14 ns, 53 ns with offset and 100 ns with offset, against 7 ns), latency bounds in core cycles, line accesses and a mix of lines and words |
| `SdramDebugPort` | [sdram_debug_port.py](../../../tests/python/unittests/ram/sdram_debug_port.py) | core accesses concurrent with the host, with a wait bound |
| `DataCache`, `DataCacheWriteThrough` and `AxiSdramSlave` | [axi_sdram_slave.py](../../../tests/python/unittests/barramento/axi_sdram_slave.py) and the cache modules | the bridge behind the cache and the AXI slave, with line and word bursts |
| `SdramCpuBridgeWindowNeutral`, `SdramCpuBridgeWindowMsb0`, `SdramCpuBridgeWindowMsb1`, `SdramCpuBridgeWindow16`, `SdramCpuBridgeWindow48` and `SdramCpuBridgeWindowMsb1Offset` | [sdram_cpu_bridge_window.py](../../../tests/python/unittests/ram/sdram_cpu_bridge_window.py) | the address the controller receives for each combination of `fixed_msb` and `word_offset`, in read, write and line |
| `SdramWindow` | [sdram_window.py](../../../tests/python/unittests/ram/sdram_window.py) | the two bridges in `sdram_system` with the controller and the chip model: the data bridge writes the upper half, the instruction bridge reads only the lower half, and the host sees the whole chip |
| `SdramCpuBridgeEarly` | [sdram_cpu_bridge_early.py](../../../tests/python/unittests/ram/sdram_cpu_bridge_early.py) | with `early_rdata`, new word and line already at ready and after the advance, and a write that leaves the read data |

The formal proof in `formal/sdram_cpu_bridge` checks the address with the defaults and with a window (`fixed_msb` `'1'` and `word_offset` 16), and the mutants of that window (loose fixed bit, lost offset and wrong offset) fail it. With `early_rdata`, the same proof runs on a netlist where a finished read already shows the captured data, with the mutants that do not show it or show it on a write.

The instruction instance uses the same description as the data instance, and only the window test drives it.

## 6. Wide line of eight words

The generic `line_words` (4 or 8, default 4) enables the wide line request of eight words aligned to 32 bytes, asked with `line` together with `line_wide`, with words 4 to 7 on the `_y` signals (128 data bits and 16 byte-enable bits, word 4 in the lowest bits). With `line_words` equal to 4, no register or logic for the `_y` signals is generated and the behavior is the usual one. The core side gains `i_line_wide`, `i_wdata_y`, `i_byteena_y` and `o_rdata_y`, and the controller side `o_c_line_wide`, `o_c_wdata_y`, `o_c_be_y` and `i_c_rdata_y`, with the same contract as extra words 1 to 3 (`rdata_y` changes only on `mem_advance`).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).
