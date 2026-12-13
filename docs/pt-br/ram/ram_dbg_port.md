# ram_dbg_port

🌐 [Português](../../pt-br/ram/ram_dbg_port.md) · [English](../../en/ram/ram_dbg_port.md)

## 1. Função do componente no SoC

Um chip de uma porta só, como a [SRAM](sram_ctrl.md), não tem uma entrada para o computador hospedeiro. Este bloco fica entre quem usa o chip e o chip e dá ao hospedeiro o mesmo caminho pela JTAG que a [SDRAM](sdram_debug.md) tem. O hospedeiro carrega um programa e lê e escreve a memória com o [mestre de depuração](sdram_dbg_master.md) e a casca JTAG da SDRAM.

## 2. Interface

| Grupo | Portas | Papel |
| :--- | :--- | :--- |
| Núcleo | `i_addr`, `i_rden`, `i_wren`, `i_wdata`, `i_byteena`, `i_line`, `i_wdata_x`, `i_advance`, `o_ready`, `o_rdata`, `o_rdata_x` | O [contrato de dados do chip de RAM](ram_chip.md) |
| Hospedeiro | `i_dbg_req_tog`, `o_dbg_ack_tog`, `i_dbg_we`, `i_dbg_addr`, `i_dbg_wdata`, `i_dbg_be`, `o_dbg_rdata` | Um acesso de palavra por inversão do pedido, com o endereço de palavra contado do começo do chip |
| Chip | `o_addr`, `o_rden`, `o_wren`, `o_wdata`, `o_byteena`, `o_line`, `o_wdata_x`, `o_advance`, `i_ready`, `i_rdata`, `i_rdata_x` | O mesmo contrato, do lado do chip |
| Resets | `i_rst`, `i_cpu_rst` | O do bloco e o do núcleo |

O generic `addr_bits` (padrão 23) é o número de bits do endereço de palavra do mestre de depuração. Os três lados usam o mesmo relógio.

## 3. Comportamento

| Situação | Efeito |
| :--- | :--- |
| Chip livre e um pedido | O pedido é registrado na borda e chega ao chip no ciclo seguinte |
| Os dois pedindo | Ganha o que não foi atendido por último, o núcleo na primeira vez |
| Leitura do hospedeiro | O dado que o núcleo vê não muda |
| Reset do núcleo | O hospedeiro segue atendido, e um acesso do núcleo em curso termina sozinho |

O reset do bloco e o do chip não podem depender do reset do núcleo, para o programa poder ser carregado com o núcleo preso.

## 4. Integração

Com dados e instruções no mesmo chip, o [ram_port_arbiter](ram_port_arbiter.md) junta as duas portas antes deste bloco. O pedido de parada do mestre de depuração soma-se ao reset do núcleo e entra em `i_cpu_rst`. A casca JTAG usa um índice de instância próprio, diferente do da SDRAM.

## 5. Verificação

O teste `RamDbgPort` confere os dois lados, a concessão e o reset do núcleo no meio de um acesso. A prova formal está em [blocks.md](../formal/blocks.md).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
