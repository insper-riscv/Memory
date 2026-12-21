# Memory

🌐 [Português](README.md) · [English](README.en.md)

Memórias, caches e pontes de barramento do SoC RISC-V RV32, escritas em VHDL.
O core, os periféricos e os topos ficam em outros repositórios da [insper-riscv](https://github.com/insper-riscv).

## 1. O que há no repositório

Os fontes ficam em `src/`. As pastas `SoC/` guardam VHDL portável, e o código de cada alvo fica separado.

### 1.1. Memória interna da FPGA ou do ASIC

| Bloco | O que faz |
| :--- | :--- |
| [`block_ram`](docs/pt-br/block_ram/block_ram.md) | Memória em bloco, com versões para FPGA Intel e ASIC. |
| [`lut_ram`](docs/pt-br/block_ram/lut_ram.md) | Memória em lógica, com as mesmas portas da `block_ram`. |
| [`boot_memory`](docs/pt-br/rom/boot_memory.md) | Memória de boot, de 4 KB por padrão. |
| [`flash`](docs/pt-br/rom/flash.md) | Memória de instruções interna, de duas portas. |
| [`lut_flash`](docs/pt-br/rom/lut_flash.md) | Memória de instruções interna guardada em lógica. |
| [`flash_store`](docs/pt-br/rom/flash_store.md) | Armazenamento interno do chip de flash emulado. |
| [`ram`](docs/pt-br/ram/ram.md) | Memória de dados interna, de 256 KB por padrão. |
| [`onchip_ram_port`](docs/pt-br/ram/onchip_ram_port.md) | Permite colocar a memória de dados interna atrás de cache. |

### 1.2. SDRAM

| Bloco | O que faz |
| :--- | :--- |
| [`sdram_ctrl`](docs/pt-br/ram/sdram_ctrl.md) | Controlador de SDRAM, com geometria ajustável por generics. |
| [`sdram_cpu_bridge`](docs/pt-br/ram/sdram_cpu_bridge.md) | Leva o acesso do core ao clock do controlador. |
| [`sdram_arbiter`](docs/pt-br/ram/sdram_arbiter.md) | Divide o controlador entre dados, instruções e depuração. |
| [`sdram_jtag_core`](docs/pt-br/ram/sdram_jtag_core.md) | Recebe pela JTAG os comandos de depuração do computador. |
| [`sdram_dbg_master`](docs/pt-br/ram/sdram_dbg_master.md) | Executa esses comandos na SDRAM. |
| [`sdram_bist`](docs/pt-br/ram/sdram_bist.md) | Autoteste que exercita o controlador sem o core. |

### 1.3. SRAM e chips de uma porta

| Bloco | O que faz |
| :--- | :--- |
| [`sram_ctrl`](docs/pt-br/ram/sram_ctrl.md) | Controlador de SRAM assíncrona de 16 bits. |
| [`ram_port_arbiter`](docs/pt-br/ram/ram_port_arbiter.md) | Divide um chip de uma porta entre dados e instruções. |
| [`ram_dbg_port`](docs/pt-br/ram/ram_dbg_port.md) | Dá ao computador acesso a um chip de uma porta. |

### 1.4. Flash

| Bloco | O que faz |
| :--- | :--- |
| [`flash_loader`](docs/pt-br/rom/flash_loader.md) | Grava a memória de instruções interna pela JTAG. |
| [`nor_flash_ctrl`](docs/pt-br/rom/nor_flash_ctrl.md) | Controlador de flash NOR paralela: lê, grava e apaga. |
| [`epcs_ctrl`](docs/pt-br/rom/epcs_ctrl.md) | Lê a flash serial EPCS e grava a região de usuário. |
| [`epcs_xip`](docs/pt-br/rom/epcs_xip.md) | Busca instruções direto da flash EPCS. |
| [`max10_flash`](docs/pt-br/rom/max10_flash.md) | Lê, grava e apaga a flash interna do MAX 10. |
| [`max10_xip`](docs/pt-br/rom/max10_xip.md) | Busca instruções direto da flash do MAX 10. |

### 1.5. Caches e roteamento

| Bloco | O que faz |
| :--- | :--- |
| [`icache`](docs/pt-br/cache/icache.md) | Cache de instruções, de mapeamento direto. |
| [`dcache`](docs/pt-br/cache/dcache.md) | Cache de dados, de mapeamento direto. |
| [`ifetch_bridge`](docs/pt-br/cache/ifetch_bridge.md) | Busca instruções na memória externa sem cache. |
| [`mem_region_router`](docs/pt-br/cache/mem_region_router.md) | Encaminha cada pedido à flash ou à SDRAM. |
| [`mem_range_decoder`](docs/pt-br/cache/mem_range_decoder.md) | Junta vários chips de memória em faixas de endereço. |
| [`flash_arbiter`](docs/pt-br/cache/flash_arbiter.md) | Divide o chip de flash entre dois mestres. |
| [`flash_chip`](docs/pt-br/rom/flash_chip.md) | Modelo do chip de flash externo, somente leitura, com latência configurável. |
| [`flash_cmd_port`](docs/pt-br/rom/flash_cmd_port.md) | Porta de comandos (apagar, gravar, proteger) do modelo do chip de flash. |
| [`latency_counter`](docs/pt-br/latency/latency_counter.md) | Conta a latência dos modelos de memória emulados. |

### 1.6. Pontes de barramento

| Bloco | O que faz |
| :--- | :--- |
| [`axi_master_bridge`](docs/pt-br/bus/axi_master_bridge.md) | Transforma o acesso do core em transações AXI4. |
| [`axi_slave_word_bridge`](docs/pt-br/bus/axi_slave_word_bridge.md) | Coloca uma memória atrás de um escravo AXI4. |

### 1.7. Simulação e verificação

| Caminho | O que há |
| :--- | :--- |
| `src/**/sim/` | Modelos de chip e sistemas de teste. |
| `tests/` | Testes em cocotb e em VHDL. |
| `formal/` | Provas formais, uma pasta por bloco. |
| `chips/` | Um arquivo YAML por chip, com os tempos dele. |

## 2. Como usar e testar

```bash
git clone --recurse-submodules https://github.com/insper-riscv/Memory.git
cd Memory
docker run --rm -v "$PWD:/workspace" -w /workspace ghcr.io/insper-riscv/ci-vhdl:latest \
  bash -c "uv sync && make check && make test && make paths && make formal"
```

A imagem vem do [Infra](https://github.com/insper-riscv/Infra) e já traz as ferramentas.

| Comando | O que faz |
| :--- | :--- |
| `make check` | Analisa o VHDL com o GHDL e confere os tempos dos chips. |
| `make test` | Roda os testes em cocotb; `TEST=RAM` escolhe um só. |
| `make paths` | Confere o `paths.yaml` e a árvore do repositório. |
| `make formal` | Roda as provas formais; `FORMAL_ENGINE` escolhe o solver. |

O `make check` deixa de fora os IPs do Quartus, que exigem a biblioteca `altera_mf`.
Quem os cobre é a simulação do topo de hardware no [Tests](https://github.com/insper-riscv/Tests).

## 3. Por onde começar

| Quero | Leia |
| :--- | :--- |
| Ligar uma memória ao meu projeto | [Contrato de uma memória](docs/pt-br/contracts/contrato-de-memoria.md) |
| Entender a cache de dados e o AXI4 | [Cache de dados e barramento](docs/pt-br/bus/dcache_axi.md) |
| Achar o documento de um bloco | [Índice da documentação](docs/pt-br/README.md) |
| Contribuir | [Guia de contribuição](CONTRIBUTING.md) |

Autores em [AUTHORS.md](AUTHORS.md) e dados de citação em [CITATION.cff](CITATION.cff).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
