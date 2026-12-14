# lut_flash

🌐 [Português](../../pt-br/rom/lut_flash.md) · [English](../../en/rom/lut_flash.md)

Memória de instruções interna de duas portas que guarda o conteúdo em lógica da FPGA, e não nos blocos de RAM. As portas e o comportamento de leitura são os da [flash](flash.md), então o topo troca uma pela outra sem mudar as ligações.

## 1. Função do componente no SoC

A porta A atende o estágio de busca de instruções. A porta B atende o estágio MEM, que lê a memória como dado, e o carregador [flash_loader](flash_loader.md), que a escreve com o núcleo parado. O conteúdo inicial é o do arquivo `.mif`, gravado no bitstream.

## 2. Interface

### 2.1. Generics

| Generic | Tipo | Padrão | Significado |
| :--- | :--- | :--- | :--- |
| `size_bytes` | `positive` | 32768 | Tamanho em bytes, potência de dois |
| `init_file` | `string` | `./init.mif` | Arquivo `.mif` do conteúdo inicial |
| `ram_style` | `string` | `MLAB, no_rw_check` | `MLAB, no_rw_check` escolhe a memória com escrita, e `logic` escolhe duas ROMs |

### 2.2. Portas

As portas são as da [flash](flash.md), com o mesmo nome, a mesma largura e o mesmo padrão.

## 3. Comportamento

| `ram_style` | Construção | Escrita pela porta B | Famílias |
| :--- | :--- | :--- | :--- |
| `MLAB, no_rw_check` | [lut_ram](../block_ram/lut_ram.md) de duas leituras, escrita pela porta B | Vale e é lida nas duas portas | Com MLAB (Cyclone V) |
| `logic` | Duas ROMs da [lut_ram](../block_ram/lut_ram.md), uma por porta de leitura | Ignorada | Sem MLAB (Cyclone IV E, MAX 10) |

Os registradores não recebem o conteúdo de um arquivo no Quartus, então sem MLAB o conteúdo só muda gerando o bitstream de novo, e o carregador da JTAG não o regrava. Com MLAB o carregador regrava o conteúdo, mas o Editor de Conteúdo de Memória em Sistema não alcança esta memória, que só ele enxerga em blocos de RAM.

A leitura é síncrona e sem registrador de saída nas duas portas: o endereço é capturado na borda do clock da porta e a palavra aparece na saída logo depois dela.

## 4. Verificação

Os testes `LutFlash` e `LutFlashRegisters` simulam os dois estilos no GHDL. O primeiro confere o conteúdo inicial nas duas portas e a escrita da porta B lida pela porta A. O segundo confere o conteúdo inicial e que a escrita da porta B não o altera.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
