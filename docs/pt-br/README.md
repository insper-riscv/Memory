# Documentação

🌐 [Português](../pt-br/README.md) · [English](../en/README.md)

Um documento por bloco ou assunto. Para a visão geral, veja o [README](../../README.md).

## 1. Contratos e chips

| Documento | Assunto |
| :--- | :--- |
| [Contrato de uma memória](contracts/contrato-de-memoria.md) | Pinos, tempo, clock e largura que uma memória cumpre. |
| [Catálogo de chips](chips/catalogo.md) | Os arquivos YAML com os tempos de cada chip. |

## 2. Memória interna

| Documento | Assunto |
| :--- | :--- |
| [`block_ram`](block_ram/block_ram.md) | Memória em bloco, com versões para FPGA Intel e ASIC. |
| [`lut_ram`](block_ram/lut_ram.md) | Memória em lógica, com as mesmas portas da `block_ram`. |
| [`boot_memory`](rom/boot_memory.md) | Memória de boot, de 4 KB por padrão. |
| [`flash`](rom/flash.md) | Memória de instruções interna, de duas portas. |
| [`lut_flash`](rom/lut_flash.md) | Memória de instruções interna guardada em lógica. |
| [`ram`](ram/ram.md) | Memória de dados interna, de 256 KB por padrão. |
| [`onchip_ram_port`](ram/onchip_ram_port.md) | Permite colocar a memória de dados interna atrás de cache. |
| [`block_ram` do ASIC](block_ram/block_ram_asic.md) | Macros de ROM e SRAM no lugar da FPGA. |
| [`flash_store`](rom/flash_store.md) | Armazenamento que fica atrás do `flash_chip`. |

## 3. SDRAM

| Documento | Assunto |
| :--- | :--- |
| [`sdram_ctrl`](ram/sdram_ctrl.md) | Controlador de SDRAM, com geometria ajustável por generics. |
| [`sdram_cpu_bridge`](ram/sdram_cpu_bridge.md) | Leva o acesso do core ao clock do controlador. |
| [`sdram_arbiter`](ram/sdram_arbiter.md) | Divide o controlador entre dados, instruções e depuração. |
| [`sdram_jtag_core`](ram/sdram_jtag_core.md) | Recebe pela JTAG os comandos de depuração do computador. |
| [`sdram_dbg_master`](ram/sdram_dbg_master.md) | Executa esses comandos na SDRAM. |
| [`sdram_bist`](ram/sdram_bist.md) | Autoteste que exercita o controlador sem o core. |
| [`sdram_pkg`](ram/sdram_pkg.md) | Geometria, tempos e comandos do chip. |
| [Tempos](ram/sdram_timings.md) | Origem de cada tempo na folha de dados. |
| [Pedidos de linha](ram/sdram_line.md) | Como quatro palavras saem de uma vez. |
| [Leituras menores que a palavra](ram/sdram_subword_read.md) | Byte e meia palavra num chip de 16 bits. |
| [Cruzamento de clock](ram/sdram_clock_crossing.md) | Como o pedido passa entre os dois clocks. |
| [Porta de depuração](ram/sdram_debug.md) | Acesso do computador à SDRAM com o core rodando. |
| [Protocolo JTAG](ram/sdram_jtag_protocol.md) | O que o computador envia e recebe. |

## 4. SRAM e chips de uma porta

| Documento | Assunto |
| :--- | :--- |
| [`sram_ctrl`](ram/sram_ctrl.md) | Controlador de SRAM assíncrona de 16 bits. |
| [`ram_port_arbiter`](ram/ram_port_arbiter.md) | Divide um chip de uma porta entre dados e instruções. |
| [`ram_dbg_port`](ram/ram_dbg_port.md) | Dá ao computador acesso a um chip de uma porta. |
| [`ram_pkg`](ram/ram_pkg.md) | Traduz o endereço para a janela do chip. |

## 5. Flash

| Documento | Assunto |
| :--- | :--- |
| [`flash_loader`](rom/flash_loader.md) | Grava a memória de instruções interna pela JTAG. |
| [`nor_flash_ctrl`](rom/nor_flash_ctrl.md) | Controlador de flash NOR paralela: lê, grava e apaga. |
| [`epcs_ctrl`](rom/epcs_ctrl.md) | Lê a flash serial EPCS e grava a região de usuário. |
| [`epcs_xip`](rom/epcs_xip.md) | Busca instruções direto da flash EPCS. |
| [`max10_flash`](rom/max10_flash.md) | Lê, grava e apaga a flash interna do MAX 10. |
| [`max10_xip`](rom/max10_xip.md) | Busca instruções direto da flash do MAX 10. |
| [`flash_jtag_core`](rom/flash_jtag_core.md) | Porta JTAG do carregador. |
| [`chip_timing_pkg`](rom/chip_timing_pkg.md) | Tempos da flash NOR e da SRAM. |

## 6. Caches e roteamento

| Documento | Assunto |
| :--- | :--- |
| [`icache`](cache/icache.md) | Cache de instruções, de mapeamento direto. |
| [`dcache`](cache/dcache.md) | Cache de dados, de mapeamento direto. |
| [`ifetch_bridge`](cache/ifetch_bridge.md) | Busca instruções na memória externa sem cache. |
| [`mem_region_router`](cache/mem_region_router.md) | Encaminha cada pedido à flash ou à SDRAM. |
| [`mem_range_decoder`](cache/mem_range_decoder.md) | Junta vários chips de memória em faixas de endereço. |
| [`flash_arbiter`](cache/flash_arbiter.md) | Divide o chip de flash entre dois mestres. |
| [`cache_pkg`](cache/cache_pkg.md) | Funções comuns às caches e ao roteador. |

## 7. Pontes de barramento

| Documento | Assunto |
| :--- | :--- |
| [`axi_master_bridge`](barramento/axi_master_bridge.md) | Transforma o acesso do core em transações AXI4. |
| [`axi_slave_word_bridge`](barramento/axi_slave_word_bridge.md) | Coloca uma memória atrás de um escravo AXI4. |
| [Cache de dados e AXI4](barramento/dcache_axi.md) | Visão do conjunto e como verificá-lo. |
| [Decisões](barramento/dcache_axi_decisions.md) | Por que a cache e o barramento são assim. |

## 8. Modelos de simulação e apoio

| Documento | Assunto |
| :--- | :--- |
| [`ram_simulation`](ram/ram_simulation.md) | Modelo da memória de dados interna. |
| [`rom_simulation`](rom/rom_simulation.md) | Modelo de ROM com duas portas de leitura. |
| [`flash_simulation`](rom/flash_simulation.md) | Modelo da memória de instruções interna. |
| [`ram_chip`](ram/ram_chip.md) | Modelo de memória externa com latência configurável. |
| [`flash_chip`](rom/flash_chip.md) | Modelo de chip de flash, só leitura. |
| [`flash_cmd_port`](rom/flash_cmd_port.md) | Comandos de apagar, gravar e proteger do modelo. |
| [`sdram_model`](ram/sdram_model.md) | Modelo que reprova violações do chip de SDRAM. |
| [`sram_model`](ram/sram_model.md) | Modelo que confere os tempos da SRAM. |
| [`nor_flash_model`](rom/nor_flash_model.md) | Modelo que confere os tempos da flash NOR. |
| [`latency_counter`](latency/latency_counter.md) | Contagem de latência usada pelos modelos e controladores. |
| [`sim_util_pkg`](sim/sim_util_pkg.md) | Utilidades comuns aos modelos. |

## 9. Provas formais

| Documento | Assunto |
| :--- | :--- |
| [Árbitro da SDRAM](formal/formal.md) | O fluxo de prova e as propriedades do árbitro. |
| [Demais blocos](formal/blocks.md) | O que as outras provas garantem. |

## 10. Defeitos e armadilhas

| Documento | Assunto |
| :--- | :--- |
| [Store de byte no AXI4](bugs/AXI_UNALIGNED_BYTE_STORE.md) | Endereço não alinhado recusado pelo escravo. |
| [Coerência com o computador](bugs/CACHE_HOST_COHERENCE.md) | Cache write-back escondendo resultados. |
| [Mestre AXI4 disputado](bugs/CACHE_MASTER_SHARING.md) | Cache e core usando o mesmo mestre. |
| [Contagem de 24 bits](bugs/FILL_COUNT_24_BITS.md) | Preenchimento da SDRAM inteira lido como vazio. |
| [Leitura de status pela JTAG](bugs/JTAG_STATUS_POLL.md) | Uma consulta que iniciava outro comando. |
| [VHDL no Quartus](bugs/QUARTUS_VHDL_SUBSET.md) | Código aceito pelo GHDL e recusado pelo Quartus. |
| [Reset do modelo da SDRAM](bugs/SDRAM_MODEL_RESET_COMMAND.md) | Comando rejeitado na borda do reset. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
