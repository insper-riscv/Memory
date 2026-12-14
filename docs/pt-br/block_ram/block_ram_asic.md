# block_ram (ASIC)

🌐 [Português](../../pt-br/block_ram/block_ram_asic.md) · [English](../../en/block_ram/block_ram_asic.md)

Versão da [block_ram](block_ram.md) para o alvo ASIC. A entidade é a mesma, e por isso a BOOT_MEMORY e as memórias de instruções e de dados não mudam; a arquitetura troca a megafunção da FPGA por macros de memória que o fluxo de ASIC fornece.

## 1. Escolha das macros

| `operation_mode` | `init_file` | Macros |
| :--- | :--- | :--- |
| `"SINGLE_PORT"` | um arquivo | uma `rom_1r` |
| `"SINGLE_PORT"` | `"UNUSED"` | uma `sram_1rw` |
| `"BIDIR_DUAL_PORT"` | um arquivo | duas `rom_1r` com o mesmo conteúdo |
| `"BIDIR_DUAL_PORT"` | `"UNUSED"` | uma `sram_2rw` |

Uma memória com conteúdo inicial é uma ROM de máscara, e as entradas de escrita são ignoradas; conteúdo inicial com escrita por byte falha na elaboração. Na ROM de duas portas cada porta lê a sua cópia, de modo que a área da memória de instruções é o dobro do conteúdo.

As macros são instanciadas por `component` e não têm arquitetura na lista de síntese. A síntese as mantém na netlist como caixas-pretas, com os generics como parâmetros.

## 2. Interface das macros

| Macro | Generics | Portas |
| :--- | :--- | :--- |
| `rom_1r` | `word_count`, `address_width`, `data_width`, `init_file` | `i_clk`, `i_address`, `i_rden`, `o_q` |
| `sram_1rw` | `word_count`, `address_width`, `data_width`, `byte_lanes` | `i_clk`, `i_address`, `i_byteena`, `i_data`, `i_rden`, `i_wren`, `o_q` |
| `sram_2rw` | `word_count`, `address_width`, `data_width` | `i_clk_a`, `i_address_a`, `i_data_a`, `i_rden_a`, `i_wren_a`, `o_q_a` e as mesmas da porta B |

O `init_file` identifica o conteúdo que a máscara grava.

## 3. Contrato de comportamento

Os modelos de `src/block_ram/asic/sim/` definem o que a macro real precisa cumprir.

| Situação | Comportamento |
| :--- | :--- |
| Leitura | A borda de subida captura o endereço e a palavra sai um ciclo depois |
| `i_rden` em `'0'` | A saída conserva o valor |
| Ciclo de escrita | Grava os bytes habilitados; a saída não é garantida, não há write-through |
| Partida de uma SRAM | Conteúdo indefinido |
| Partida de uma ROM | O conteúdo do arquivo `.mif` de nome `init_file` |

O contrato não pede write-through nem conteúdo inicial da SRAM. A `block_ram` da FPGA devolve o dado novo numa leitura e escrita simultâneas, mas o núcleo decodifica carga e armazenamento em instruções diferentes e nunca habilita as duas no mesmo ciclo, e o modelo avisa se isso acontecer. O software copia `.data` e zera `.bss` antes de usar.

## 4. Verificação

Os testes `BlockRamAsicRom`, `BlockRamAsicSram` e `BlockRamAsicDual` simulam a arquitetura sobre os modelos.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
