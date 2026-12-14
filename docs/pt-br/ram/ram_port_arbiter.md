# ram_port_arbiter

🌐 [Português](../../pt-br/ram/ram_port_arbiter.md) · [English](../../en/ram/ram_port_arbiter.md)

## 1. Função do componente no SoC

O SoC acessa a memória de dados externa por duas portas, a de dados e a da busca de instruções. Este árbitro deixa um chip de uma porta só, como a [SRAM](sram_ctrl.md) ou a [RAM emulada em bloco](onchip_ram_port.md), atender às duas. A [SDRAM](sdram_arbiter.md) e o [chip de simulação](ram_chip.md) já têm as duas portas e não passam por ele.

## 2. Interface

O bloco não tem generics. O mestre A é a porta de dados e o mestre B, a de instruções.

| Grupo | Portas | Sentido do pedido |
| :--- | :--- | :--- |
| Mestre A | `i_a_addr`, `i_a_rden`, `i_a_wren`, `i_a_wdata`, `i_a_byteena`, `i_a_line`, `i_a_wdata_x`, `i_a_advance`, `o_a_ready`, `o_a_rdata`, `o_a_rdata_x` | Leitura e escrita, de palavra ou de linha |
| Mestre B | `i_b_addr`, `i_b_rden`, `i_b_line`, `i_b_advance`, `o_b_ready`, `o_b_rdata`, `o_b_rdata_x` | Só leitura |
| Chip | `o_addr`, `o_rden`, `o_wren`, `o_wdata`, `o_byteena`, `o_line`, `o_wdata_x`, `o_advance`, `i_ready`, `i_rdata`, `i_rdata_x` | O mesmo contrato, do lado do chip |

## 3. Comportamento

### 3.1. Contrato

Cada mestre vê o [contrato de dados do chip de RAM](ram_chip.md). O pedido fica no barramento até o pronto, o pronto é um nível até o avanço e o dado lido só muda na borda do avanço de uma leitura. O chip precisa baixar o pronto no ciclo seguinte ao avanço, como os chips de RAM do repositório fazem.

### 3.2. Concessão

| Situação | Efeito |
| :--- | :--- |
| Chip livre e um pedido | O mestre vira dono na borda, e o chip vê o pedido no ciclo seguinte |
| Chip livre e os dois pedindo | Ganha o que não foi atendido por último, o A na primeira vez |
| Dono em acesso | Nada o interrompe |
| Pronto do chip junto com o avanço do dono | O chip fica livre |

Cada acesso leva um ciclo a mais que no chip sozinho. Um pedido espera no máximo o próprio acesso e um do outro mestre.

### 3.3. Dado lido

O chip tem um só registrador de leitura, que o acesso do outro mestre troca. Cada mestre tem o próprio registrador, e o dado que ele vê só muda no fim de uma leitura dele. Uma escrita não o muda.

## 4. Integração

Atrás de um [decodificador de faixas](../cache/mem_range_decoder.md) por porta, cada chip de uma porta tem o seu árbitro. O sistema de teste em [dmem_range_system.vhd](../../../src/RAM/SoC/sim/dmem_range_system.vhd) mostra a ligação com a SRAM e com a RAM emulada. O habilita de bytes das palavras 1 a 3 de uma linha vai fixo ao chip, porque a porta de RAM do SoC não o tem.

## 5. Verificação

O teste `RamPortArbiter` confere a concessão e o dado de cada mestre. Os testes `DmemRangeSystem` e `DmemRangeSystemSlow` de `tests/python/tests.json` exercitam o árbitro com a SRAM e com a RAM emulada. A prova formal está em [blocks.md](../formal/blocks.md).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
